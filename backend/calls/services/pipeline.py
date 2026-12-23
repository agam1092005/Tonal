"""Real-time audio pipeline orchestrating ASR -> Translation -> Guardrails -> TTS."""

import base64
import logging
import time
from typing import Optional

from calls.models import Transcription
from calls.services.guardrails import GuardrailProcessor
from calls.services.translation import TranslationService
from calls.services.tts import TTSService

logger = logging.getLogger(__name__)

TTS_LANGUAGE_MAP = {
    "en": "en-IN",
    "hi": "hi-IN",
    "en-US": "en-US",
    "en-IN": "en-IN",
    "hi-IN": "hi-IN",
}


class RealTimePipeline:
    """Synchronous-per-turn pipeline running inside the WebSocket consumer event loop."""

    def __init__(
        self,
        user,
        call,
        source_lang: str = "en",
        target_lang: str = "hi",
        voice_gender: str = "male",
        direction: str = "incoming",
        translation_service: Optional[TranslationService] = None,
        guardrail_processor: Optional[GuardrailProcessor] = None,
        tts_service: Optional[TTSService] = None,
    ):
        self.user = user
        self.call = call
        self.source_lang = source_lang
        self.target_lang = target_lang
        self.voice_gender = voice_gender
        self.direction = direction
        self.translation_service = translation_service or TranslationService(source_lang, target_lang)
        self.guardrail_processor = guardrail_processor or GuardrailProcessor(user=user, call=call)
        tts_lang = TTS_LANGUAGE_MAP.get(target_lang, "en-US")
        self.tts_service = tts_service or TTSService(language_code=tts_lang, voice_gender=voice_gender)
        self._recent_finals: dict[str, float] = {}
        self._echo_dedup_window_s = 5.0

    def warmup(self) -> None:
        """Eagerly initialize Translate and TTS SDK clients to avoid first-turn cold-start latency."""
        try:
            _ = self.translation_service.translate_client
        except Exception as exc:
            logger.debug("Translate client warmup skipped: %s", exc)
        try:
            _ = self.tts_service.client
        except Exception as exc:
            logger.debug("TTS client warmup skipped: %s", exc)

    def process_transcript(self, asr_result: dict, target_register: str = "formal") -> dict:
        """Process a single ASR result through translation and guardrails.

        Saves final transcripts to PostgreSQL and returns a structured stage payload
        ready for the WebSocket consumer to emit (and optionally hold for HITL approval).
        """
        start = time.monotonic()
        original_text = asr_result.get("text", "")
        is_final = bool(asr_result.get("is_final", False))
        confidence = asr_result.get("confidence")
        timestamp = asr_result.get("timestamp", time.time())

        if not is_final:
            return {
                "type": "transcription",
                "text": original_text,
                "confidence": confidence,
                "is_final": False,
                "timestamp": timestamp,
                "holds_active": False,
            }

        # Ignore tiny noise/punctuation-only ASR fragments (< 2 words or < 5 chars)
        cleaned = original_text.strip(" .,!?;:-—")
        if len(cleaned) < 5 or (len(cleaned.split()) < 2 and len(cleaned) < 8):
            return {
                "type": "transcription",
                "text": original_text,
                "confidence": confidence,
                "is_final": False,
                "timestamp": timestamp,
                "holds_active": False,
            }

        # Suppress rapid echo loops (exact same final phrase within 5 seconds)
        norm_key = " ".join(cleaned.lower().split())
        now_mono = time.monotonic()
        last_seen = self._recent_finals.get(norm_key)
        if last_seen is not None and (now_mono - last_seen) < self._echo_dedup_window_s:
            logger.info(
                "Suppressed duplicate echo phrase (call=%s, delta=%.2fs)",
                self.call.id if self.call else None,
                now_mono - last_seen,
            )
            return {
                "type": "transcription",
                "text": original_text,
                "confidence": confidence,
                "is_final": False,
                "timestamp": timestamp,
                "holds_active": False,
            }
        self._recent_finals[norm_key] = now_mono
        if len(self._recent_finals) > 50:
            cutoff = now_mono - self._echo_dedup_window_s
            self._recent_finals = {k: v for k, v in self._recent_finals.items() if v >= cutoff}

        # Stage 1: Translation
        t_start = time.monotonic()
        trans_meta = self.translation_service.translate_with_metadata(original_text)
        translated_text = trans_meta["translated"]
        translation_ms = round((time.monotonic() - t_start) * 1000, 2)

        # Stage 2: Guardrails
        g_start = time.monotonic()
        guardrail_result = self.guardrail_processor.process(translated_text, target_register=target_register)
        guardrail_ms = round((time.monotonic() - g_start) * 1000, 2)

        # Persist final transcription record
        transcription = None
        if self.call is not None:
            transcription = Transcription.objects.create(
                call=self.call,
                original_text=original_text,
                translated_text=guardrail_result["processed"],
                source_language=self.source_lang,
                target_language=self.target_lang,
                confidence=confidence,
                is_final=True,
            )

        total_ms = round((time.monotonic() - start) * 1000, 2)
        logger.info(
            "Pipeline turn processed (call=%s, trans=%.1fms, guard=%.1fms, total=%.1fms, hold=%s)",
            self.call.id if self.call else None,
            translation_ms,
            guardrail_ms,
            total_ms,
            guardrail_result["holds_active"],
        )

        return {
            "type": "transcription",
            "direction": self.direction,
            "transcription_id": transcription.id if transcription else None,
            "text": original_text,
            "translatedText": guardrail_result["processed"],
            "confidence": confidence,
            "is_final": True,
            "timestamp": timestamp,
            "provider": trans_meta["provider"],
            "cached": trans_meta["cached"],
            "holds_active": guardrail_result["holds_active"],
            "actions": guardrail_result["actions"],
            "metrics": {
                "asr_ms": asr_result.get("latency_ms", 0.0),
                "translation_ms": translation_ms,
                "guardrail_ms": guardrail_ms,
                "total_ms": total_ms,
            },
        }

    def synthesize_tts_payload(self, text: str, timestamp: Optional[float] = None) -> dict:
        """Synthesize speech and return a WebSocket-ready base64 payload (or error metadata)."""
        start = time.monotonic()
        try:
            audio_bytes = self.tts_service.synthesize(text, user_id=self.user.id if self.user else None)
            tts_ms = round((time.monotonic() - start) * 1000, 2)
            return {
                "type": "tts",
                "direction": self.direction,
                "audio": base64.b64encode(audio_bytes).decode("ascii"),
                "timestamp": timestamp or time.time(),
                "isComplete": True,
                "tts_ms": tts_ms,
            }
        except Exception as exc:
            logger.warning("TTS synthesis failed in pipeline, skipping audio output: %s", exc)
            return {
                "type": "error",
                "code": "tts_failed",
                "message": "TTS temporarily unavailable; displaying text only.",
                "retryable": True,
            }
