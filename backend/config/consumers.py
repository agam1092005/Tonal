"""WebSocket consumers for Tonal backend."""

import asyncio
import json
import logging
import time

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.utils import timezone
from rest_framework_simplejwt.tokens import AccessToken

from calls.models import Call, GuardrailAction, Transcription
from calls.services.asr import ASRService
from calls.services.pipeline import RealTimePipeline
from core.models import GuardrailSettings, User

logger = logging.getLogger(__name__)


class TestConsumer(AsyncWebsocketConsumer):
    """Test WebSocket consumer for verifying Channels setup.

    Note: This is a test-only endpoint. Production consumers must implement
    proper authentication checks before accepting connections.
    """

    async def connect(self):
        user = self.scope.get("user")
        if not user or not user.is_authenticated:
            await self.close()
            return

        await self.accept()
        await self.send(text_data=json.dumps({"message": "WebSocket connected", "status": "ok"}))

    async def disconnect(self, close_code):
        pass

    async def receive(self, text_data=None, bytes_data=None):
        if text_data is None:
            return
        data = json.loads(text_data)
        await self.send(text_data=json.dumps({"echo": data, "status": "ok"}))


class CallConsumer(AsyncWebsocketConsumer):
    """Real-time bidirectional call WebSocket consumer (ASR -> Translate -> Guardrails -> TTS)."""

    async def connect(self):
        self.call_id = str(self.scope["url_route"]["kwargs"]["call_id"])
        self.user = None
        self.call = None
        self.pipeline = None
        self.asr_service = None
        self.audio_buffer = asyncio.Queue()
        self.tts_queue = asyncio.Queue()
        self.pipeline_task = None
        self.tts_task = None
        self.warmup_task = None
        self._pending_approval_event = None
        self._pending_approval_granted = False
        self._pending_action_id = None
        self.hold_timeout_seconds = 30
        self.binary_tts = False
        self.direction = "incoming"
        self.authenticated = False

        await self.accept()

    async def disconnect(self, close_code):
        for task in (self.pipeline_task, self.tts_task, self.warmup_task):
            if task and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        if self.call and self.call.status == "active":
            await self._mark_call_ended()

    async def receive(self, text_data=None, bytes_data=None):
        if bytes_data is not None:
            if not self.authenticated:
                await self._send_json(
                    {"type": "error", "code": "unauthorized", "message": "Authenticate first", "retryable": False}
                )
                return
            await self.audio_buffer.put(bytes_data)
            return

        if text_data is None:
            return

        try:
            payload = json.loads(text_data)
        except json.JSONDecodeError:
            await self._send_json(
                {"type": "error", "code": "invalid_json", "message": "Invalid JSON message", "retryable": False}
            )
            return

        msg_type = payload.get("type")
        if msg_type == "auth":
            await self._handle_auth(payload)
        elif msg_type == "guardrail_approval":
            await self._handle_guardrail_approval(payload)
        elif msg_type == "end_call":
            await self._handle_end_call()
        elif not self.authenticated:
            await self._send_json(
                {"type": "error", "code": "unauthorized", "message": "Authenticate first", "retryable": False}
            )
            await self.close(code=4001)

    async def _handle_auth(self, payload: dict):
        token_str = payload.get("token")
        user = await self._authenticate_jwt(token_str) if token_str else None
        if user is None:
            await self._send_json(
                {"type": "error", "code": "auth_failed", "message": "Invalid JWT token", "retryable": False}
            )
            await self.close(code=4001)
            return

        source_lang = payload.get("sourceLang", "en")
        target_lang = payload.get("targetLang", "hi")
        voice_gender = payload.get("voiceGender", "male")
        direction = payload.get("direction", "incoming")
        guardrail_overrides = payload.get("guardrails") or {}
        self.binary_tts = bool(payload.get("binaryTts", False))

        self.user = user
        self.direction = direction
        self.call = await self._get_or_create_call(user, self.call_id, source_lang, target_lang)
        self.hold_timeout_seconds = await self._apply_guardrail_overrides(user, guardrail_overrides)
        self.asr_service = ASRService(language_code=source_lang)
        self.pipeline = await self._build_pipeline(user, self.call, source_lang, target_lang, voice_gender, direction)
        self.authenticated = True

        await self._send_json(
            {"type": "ready", "callId": str(self.call.id), "direction": direction, "status": "connected"}
        )
        # Warm AWS Translate & GCP TTS clients in parallel so turn 1 has zero cold-start penalty.
        self.warmup_task = asyncio.create_task(database_sync_to_async(self.pipeline.warmup)())
        self.tts_task = asyncio.create_task(self._run_tts_loop())
        self.pipeline_task = asyncio.create_task(self._run_pipeline_loop())

    async def _handle_guardrail_approval(self, payload: dict):
        if not self.authenticated:
            return
        approved = bool(payload.get("approved", False))
        hold_id = payload.get("holdId")
        if hold_id:
            await self._update_guardrail_action(hold_id, approved)
        self._pending_approval_granted = approved
        if self._pending_approval_event:
            self._pending_approval_event.set()

    async def _handle_end_call(self):
        if not self.authenticated:
            await self.close()
            return
        for task in (self.pipeline_task, self.tts_task, self.warmup_task):
            if task and not task.done():
                task.cancel()
        summary = await self._mark_call_ended()
        try:
            await self._send_json(
                {
                    "type": "call_ended",
                    "callId": str(self.call.id),
                    "transcriptCount": summary["transcript_count"],
                    "totalDuration": summary["total_duration"],
                }
            )
            await self.close()
        except Exception:
            pass

    async def _run_pipeline_loop(self):
        async def audio_stream_gen():
            while True:
                chunk = await self.audio_buffer.get()
                yield chunk

        try:
            async for asr_result in self.asr_service.transcribe_stream(audio_stream_gen(), self.call_id):
                if "error" in asr_result:
                    await self._send_json(
                        {
                            "type": "error",
                            "code": asr_result.get("code", "asr_failed"),
                            "message": asr_result["error"],
                            "retryable": asr_result.get("retryable", True),
                        }
                    )
                    continue

                stage = await database_sync_to_async(self.pipeline.process_transcript)(asr_result)
                await self._send_json(
                    {
                        "type": "transcription",
                        "direction": self.direction,
                        "text": stage["text"],
                        "translatedText": stage.get("translatedText"),
                        "confidence": stage.get("confidence"),
                        "is_final": stage["is_final"],
                        "timestamp": stage["timestamp"],
                        "metrics": stage.get("metrics"),
                    }
                )

                if not stage["is_final"] and not stage.get("is_clause"):
                    continue

                if stage.get("holds_active"):
                    hold_action = stage["actions"][0] if stage.get("actions") else {}
                    self._pending_action_id = hold_action.get("id")
                    self._pending_approval_granted = False
                    self._pending_approval_event = asyncio.Event()

                    await self._send_json(
                        {
                            "type": "guardrail_hold",
                            "holdId": self._pending_action_id,
                            "originalText": stage["text"],
                            "translatedText": stage["translatedText"],
                            "holdReason": hold_action.get("rule", "sensitive_data"),
                            "holdTimeout": self.hold_timeout_seconds,
                        }
                    )

                    try:
                        await asyncio.wait_for(
                            self._pending_approval_event.wait(),
                            timeout=self.hold_timeout_seconds,
                        )
                    except asyncio.TimeoutError:
                        await self._send_json(
                            {
                                "type": "error",
                                "code": "hold_expired",
                                "message": "Hold expired, skipping TTS",
                                "retryable": False,
                            }
                        )
                        continue

                    if not self._pending_approval_granted:
                        continue

                # Non-blocking TTS dispatch so ASR/translation never waits for speech synthesis.
                tts_text = stage.get("ttsText")
                if tts_text is None:
                    tts_text = stage.get("translatedText")
                if tts_text:
                    await self.tts_queue.put(
                        (
                            tts_text,
                            stage["timestamp"],
                            stage.get("speed", 1.0),
                            stage.get("style", 0.05),
                        )
                    )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("Unhandled error in CallConsumer pipeline (call_id=%s): %s", self.call_id, exc)
            await self._send_json(
                {"type": "error", "code": "pipeline_error", "message": "Live pipeline error", "retryable": True}
            )

    async def _run_tts_loop(self):
        direction_byte = b"\x02" if self.direction == "outgoing" else b"\x01"
        try:
            while True:
                text, timestamp, speed, style = await self.tts_queue.get()
                if self.binary_tts:
                    try:
                        chunks = await database_sync_to_async(
                            lambda: list(self.pipeline.iter_tts_chunks(text, speed=speed, style=style))
                        )()
                        for chunk in chunks:
                            await self.send(bytes_data=direction_byte + chunk)
                    except Exception as exc:
                        logger.warning("Binary TTS streaming failed: %s", exc)
                        try:
                            await self._send_json(
                                {
                                    "type": "error",
                                    "code": "tts_failed",
                                    "message": "TTS temporarily unavailable; displaying text only.",
                                    "retryable": True,
                                }
                            )
                        except Exception:
                            return
                else:
                    payloads = await database_sync_to_async(
                        lambda: list(self.pipeline.iter_tts_payloads(text, timestamp, speed=speed, style=style))
                    )()
                    for tts_payload in payloads:
                        try:
                            await self._send_json(tts_payload)
                        except Exception:
                            return
        except asyncio.CancelledError:
            raise

    async def _send_json(self, data: dict):
        await self.send(text_data=json.dumps(data))

    @database_sync_to_async
    def _authenticate_jwt(self, token_str: str):
        try:
            validated = AccessToken(token_str)
            user_id = validated["user_id"]
            return User.objects.get(id=user_id)
        except Exception as exc:
            logger.warning("WebSocket JWT auth failed: %s", exc)
            return None

    @database_sync_to_async
    def _get_or_create_call(self, user, call_id: str, source_lang: str, target_lang: str):
        call, _ = Call.objects.get_or_create(
            id=call_id,
            defaults={
                "user": user,
                "source_language": source_lang,
                "target_language": target_lang,
                "status": "active",
            },
        )
        return call

    @database_sync_to_async
    def _apply_guardrail_overrides(self, user, overrides: dict) -> int:
        settings_obj, _ = GuardrailSettings.objects.get_or_create(user=user)
        changed = False
        mapping = {
            "sensitiveData": "sensitive_data_enabled",
            "register": "register_enabled",
            "profanity": "profanity_enabled",
        }
        for ext_key, model_field in mapping.items():
            if ext_key in overrides:
                setattr(settings_obj, model_field, bool(overrides[ext_key]))
                changed = True
        if changed:
            settings_obj.save()
        return settings_obj.hold_timeout_seconds

    @database_sync_to_async
    def _build_pipeline(
        self,
        user,
        call,
        source_lang: str,
        target_lang: str,
        voice_gender: str = "male",
        direction: str = "incoming",
    ):
        return RealTimePipeline(
            user=user,
            call=call,
            source_lang=source_lang,
            target_lang=target_lang,
            voice_gender=voice_gender,
            direction=direction,
        )

    @database_sync_to_async
    def _update_guardrail_action(self, action_id, approved: bool):
        GuardrailAction.objects.filter(id=action_id, call__user=self.user).update(user_approved=approved)

    @database_sync_to_async
    def _mark_call_ended(self) -> dict:
        if not self.call:
            return {"transcript_count": 0, "total_duration": 0}
        self.call.status = "ended"
        self.call.end_time = timezone.now()
        self.call.save(update_fields=["status", "end_time"])
        transcript_count = Transcription.objects.filter(call=self.call).count()
        duration = 0
        if self.call.start_time and self.call.end_time:
            duration = max(0, int((self.call.end_time - self.call.start_time).total_seconds()))
        else:
            duration = int(time.time())
        return {"transcript_count": transcript_count, "total_duration": duration}
