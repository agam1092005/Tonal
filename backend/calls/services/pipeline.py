"""Real-time audio pipeline orchestrating ASR -> Translation -> Guardrails -> TTS."""

import base64
import logging
import time
from typing import List, Optional

from calls.models import Transcription
from calls.services.guardrails import GuardrailProcessor
from calls.services.speech_utils import (
    compute_unspoken_tail,
    detect_prosody_style,
    estimate_speaking_speed,
    extract_ready_clause,
    protect_terms,
    restore_terms,
    should_passthrough_language,
    strip_fillers,
)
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
        glossary_terms: Optional[List] = None,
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
        cloned_voice_id = None
        if user is not None:
            try:
                voice_profile = getattr(user, "voiceprofile", None)
                if voice_profile is not None:
                    cloned_voice_id = getattr(voice_profile, "elevenlabs_voice_id", None)
            except Exception:
                cloned_voice_id = None
        self.tts_service = tts_service or TTSService(
            language_code=tts_lang,
            voice_gender=voice_gender,
            voice_id=cloned_voice_id,
        )
        self.glossary_terms = glossary_terms if glossary_terms is not None else self._load_glossary(user)
        self._recent_finals: dict[str, float] = {}
        self._recent_tts: dict[str, float] = {}
        self._echo_dedup_window_s = 8.0
        self._emitted_by_result: dict[str, str] = {}

    def _load_glossary(self, user) -> List:
        if user is None:
            return []
        try:
            from core.models import GlossaryTerm

            return list(GlossaryTerm.objects.filter(user=user, is_active=True))
        except Exception:
            return []

    def warmup(self) -> None:
        """Eagerly initialize Translate and TTS SDK clients to avoid first-turn cold-start latency."""
        try:
            _ = self.translation_service.translate_client
        except Exception as exc:
            logger.debug("Translate client warmup skipped: %s", exc)
        try:
            self.tts_service.warmup()
        except Exception as exc:
            logger.debug("TTS client warmup skipped: %s", exc)

    def _translate_with_intelligence(self, raw_text: str) -> dict:
        """Run filler cleanup, glossary/acronym protection, and code-switch passthrough."""
        cleaned = strip_fillers(raw_text)
        if should_passthrough_language(cleaned, self.source_lang, self.target_lang):
            _, mappings = protect_terms(cleaned, self.glossary_terms, protect_acronyms=False)
            display_text = restore_terms(cleaned, mappings, for_tts=False)
            tts_text = restore_terms(cleaned, mappings, for_tts=True)
            return {
                "translated": display_text,
                "tts_text": tts_text,
                "provider": "code_switch_passthrough",
                "cached": False,
                "latency_ms": 0.0,
            }

        protected, mappings = protect_terms(cleaned, self.glossary_terms, protect_acronyms=True)
        trans_meta = self.translation_service.translate_with_metadata(protected)
        display_text = restore_terms(trans_meta["translated"], mappings, for_tts=False)
        tts_text = restore_terms(trans_meta["translated"], mappings, for_tts=True)
        return {
            "translated": display_text,
            "tts_text": tts_text,
            "provider": trans_meta["provider"],
            "cached": trans_meta["cached"],
            "latency_ms": trans_meta["latency_ms"],
        }

    def process_transcript(self, asr_result: dict, target_register: str = "formal") -> dict:
        """Process a single ASR result through stabilized-clause streaming, translation, and guardrails."""
        start = time.monotonic()
        original_text = asr_result.get("text", "")
        stable_text = asr_result.get("stable_text") or ""
        result_id = asr_result.get("result_id") or ""
        is_final = bool(asr_result.get("is_final", False))
        confidence = asr_result.get("confidence")
        timestamp = asr_result.get("timestamp", time.time())
        end_time = asr_result.get("end_time")
        duration_s = (float(end_time) - float(timestamp)) if end_time is not None else None

        # Speculative clause-by-clause translation while the speaker is still talking.
        if not is_final:
            if result_id and stable_text:
                already_emitted = self._emitted_by_result.get(result_id, "")
                ready_clause = extract_ready_clause(stable_text, already_emitted)
                if ready_clause:
                    updated_prefix = f"{already_emitted} {ready_clause}".strip() if already_emitted else ready_clause
                    self._emitted_by_result[result_id] = updated_prefix
                    t_start = time.monotonic()
                    trans_meta = self._translate_with_intelligence(ready_clause)
                    translation_ms = round((time.monotonic() - t_start) * 1000, 2)
                    guardrail_result = self.guardrail_processor.process(
                        trans_meta["translated"], target_register=target_register
                    )
                    guardrail_changed = guardrail_result["processed"] != guardrail_result["original"]
                    tts_out = guardrail_result["processed"] if guardrail_changed else trans_meta["tts_text"]
                    if tts_out and not guardrail_result["holds_active"]:
                        self._recent_tts[" ".join(tts_out.strip(" .,!?;:-—।").lower().split())] = time.monotonic()
                    return {
                        "type": "transcription",
                        "direction": self.direction,
                        "text": ready_clause,
                        "translatedText": guardrail_result["processed"],
                        "ttsText": "" if guardrail_result["holds_active"] else tts_out,
                        "confidence": confidence,
                        "is_final": False,
                        "is_clause": True,
                        "timestamp": timestamp,
                        "provider": trans_meta["provider"],
                        "cached": trans_meta["cached"],
                        "holds_active": guardrail_result["holds_active"],
                        "actions": guardrail_result["actions"],
                        "speed": estimate_speaking_speed(ready_clause, duration_s),
                        "style": detect_prosody_style(ready_clause),
                        "metrics": {
                            "asr_ms": asr_result.get("latency_ms", 0.0),
                            "translation_ms": translation_ms,
                            "guardrail_ms": 0.0,
                            "total_ms": round((time.monotonic() - start) * 1000, 2),
                        },
                    }
            return {
                "type": "transcription",
                "text": original_text,
                "confidence": confidence,
                "is_final": False,
                "is_clause": False,
                "timestamp": timestamp,
                "holds_active": False,
            }

        # Ignore tiny noise/punctuation-only ASR fragments (< 2 words or < 5 chars)
        cleaned = original_text.strip(" .,!?;:-—।")
        if len(cleaned) < 5 or (len(cleaned.split()) < 2 and len(cleaned) < 8):
            return {
                "type": "transcription",
                "text": original_text,
                "confidence": confidence,
                "is_final": False,
                "is_clause": False,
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
                "is_clause": False,
                "timestamp": timestamp,
                "holds_active": False,
            }
        self._recent_finals[norm_key] = now_mono
        if len(self._recent_finals) > 50:
            cutoff = now_mono - self._echo_dedup_window_s
            self._recent_finals = {k: v for k, v in self._recent_finals.items() if v >= cutoff}

        already_emitted = self._emitted_by_result.pop(result_id, "") if result_id else ""

        # Stage 1: Translation (full text for accurate record & notes)
        t_start = time.monotonic()
        trans_meta = self._translate_with_intelligence(original_text)
        translated_text = trans_meta["translated"]
        translation_ms = round((time.monotonic() - t_start) * 1000, 2)

        # Stage 2: Guardrails
        g_start = time.monotonic()
        guardrail_result = self.guardrail_processor.process(translated_text, target_register=target_register)
        guardrail_ms = round((time.monotonic() - g_start) * 1000, 2)

        # Only speak the unspoken tail if clause streaming already spoke the prefix.
        unspoken_source = compute_unspoken_tail(original_text, already_emitted)
        if already_emitted:
            if len(unspoken_source.strip(" .,!?;:-—।")) >= 2:
                tail_meta = self._translate_with_intelligence(unspoken_source)
                tts_text = tail_meta["tts_text"]
            else:
                tts_text = ""
        else:
            guardrail_changed = guardrail_result["processed"] != guardrail_result["original"]
            tts_text = guardrail_result["processed"] if guardrail_changed else trans_meta["tts_text"]

        # Suppress translated-TTS echo loops even when ASR transcribes the echo slightly differently.
        if tts_text:
            tts_key = " ".join(tts_text.strip(" .,!?;:-—।").lower().split())
            last_tts_seen = self._recent_tts.get(tts_key)
            if last_tts_seen is not None and (now_mono - last_tts_seen) < self._echo_dedup_window_s:
                logger.info(
                    "Suppressed duplicate translated TTS echo (call=%s, delta=%.2fs)",
                    self.call.id if self.call else None,
                    now_mono - last_tts_seen,
                )
                tts_text = ""
            else:
                self._recent_tts[tts_key] = now_mono
                if len(self._recent_tts) > 50:
                    cutoff = now_mono - self._echo_dedup_window_s
                    self._recent_tts = {k: v for k, v in self._recent_tts.items() if v >= cutoff}

        # Persist final full transcription record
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
            "Pipeline turn processed (call=%s, trans=%.1fms, guard=%.1fms, total=%.1fms, hold=%s, provider=%s)",
            self.call.id if self.call else None,
            translation_ms,
            guardrail_ms,
            total_ms,
            guardrail_result["holds_active"],
            trans_meta["provider"],
        )

        return {
            "type": "transcription",
            "direction": self.direction,
            "transcription_id": transcription.id if transcription else None,
            "text": original_text,
            "translatedText": guardrail_result["processed"],
            "ttsText": tts_text,
            "confidence": confidence,
            "is_final": True,
            "is_clause": False,
            "timestamp": timestamp,
            "provider": trans_meta["provider"],
            "cached": trans_meta["cached"],
            "holds_active": guardrail_result["holds_active"],
            "actions": guardrail_result["actions"],
            "speed": estimate_speaking_speed(unspoken_source or original_text, duration_s),
            "style": detect_prosody_style(unspoken_source or original_text),
            "metrics": {
                "asr_ms": asr_result.get("latency_ms", 0.0),
                "translation_ms": translation_ms,
                "guardrail_ms": guardrail_ms,
                "total_ms": total_ms,
            },
        }

    def iter_tts_chunks(
        self,
        text: str,
        speed: float = 1.0,
        style: float = 0.05,
    ):
        """Yield raw PCM16 chunks for binary WebSocket streaming."""
        user_id = self.user.id if self.user else None
        for chunk in self.tts_service.synthesize_streaming(text, user_id=user_id, speed=speed, style=style):
            if chunk:
                yield chunk

    def iter_tts_payloads(
        self,
        text: str,
        timestamp: Optional[float] = None,
        speed: float = 1.0,
        style: float = 0.05,
    ):
        """Stream synthesized PCM16 chunks as JSON base64 payloads for legacy clients."""
        start = time.monotonic()
        user_id = self.user.id if self.user else None
        ts = timestamp or time.time()
        try:
            for chunk in self.tts_service.synthesize_streaming(text, user_id=user_id, speed=speed, style=style):
                if not chunk:
                    continue
                yield {
                    "type": "tts",
                    "direction": self.direction,
                    "audio": base64.b64encode(chunk).decode("ascii"),
                    "timestamp": ts,
                    "isComplete": False,
                    "tts_ms": round((time.monotonic() - start) * 1000, 2),
                }
        except Exception as exc:
            logger.warning("TTS streaming failed in pipeline, skipping audio output: %s", exc)
            yield {
                "type": "error",
                "code": "tts_failed",
                "message": "TTS temporarily unavailable; displaying text only.",
                "retryable": True,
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
