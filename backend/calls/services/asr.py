"""Streaming Automatic Speech Recognition (ASR) service via AWS Transcribe."""

import asyncio
import logging
import os
import time
from typing import AsyncGenerator, Optional

import boto3

logger = logging.getLogger(__name__)

ASR_LANGUAGE_MAP = {
    "en": "en-US",
    "en-US": "en-US",
    "en-IN": "en-IN",
    "hi": "hi-IN",
    "hi-IN": "hi-IN",
    "hin": "hi-IN",
}

DEFAULT_SAMPLE_RATE = 16000
DEFAULT_MAX_RETRIES = 3


class ASRService:
    """Streams 16-bit PCM (16kHz) audio to AWS Transcribe and yields transcript events."""

    def __init__(
        self,
        language_code: str = "en-US",
        transcribe_client=None,
        sample_rate: int = DEFAULT_SAMPLE_RATE,
        max_retries: int = DEFAULT_MAX_RETRIES,
    ):
        self.language_code = ASR_LANGUAGE_MAP.get(language_code, "en-US")
        self.sample_rate = sample_rate
        self.max_retries = max_retries
        self._transcribe_client = transcribe_client

    @property
    def transcribe_client(self):
        if self._transcribe_client is None:
            region = os.environ.get("AWS_REGION", "us-east-1")
            self._transcribe_client = boto3.client("transcribe", region_name=region)
        return self._transcribe_client

    async def transcribe_stream(
        self,
        audio_stream: AsyncGenerator[bytes, None],
        call_id: Optional[str] = None,
    ) -> AsyncGenerator[dict, None]:
        """Stream audio chunks and yield normalized transcript dictionaries.

        Output item shape:
            {
                "timestamp": float,
                "text": str,
                "confidence": Optional[float],
                "is_final": bool,
                "latency_ms": float,
            }
        On unrecoverable failure, yields:
            {
                "error": str,
                "code": "asr_failed",
                "retryable": True,
                "is_final": True,
            }
        """
        last_error = None
        for attempt in range(self.max_retries):
            start = time.monotonic()
            try:
                response_stream = await self._start_stream_transcription(audio_stream)
                async for event in response_stream:
                    if "TranscriptEvent" not in event:
                        continue
                    transcript = event["TranscriptEvent"].get("Transcript", {})
                    for result in transcript.get("Results", []):
                        is_final = not result.get("IsPartial", False)
                        timestamp = float(result.get("StartTime", time.time()))
                        for alt in result.get("Alternatives", []):
                            text = (alt.get("Transcript") or "").strip()
                            if not text:
                                continue
                            confidence = alt.get("Confidence")
                            latency_ms = round((time.monotonic() - start) * 1000, 2)
                            yield {
                                "timestamp": timestamp,
                                "text": text,
                                "confidence": confidence,
                                "is_final": is_final,
                                "latency_ms": latency_ms,
                            }
                return
            except Exception as exc:
                last_error = exc
                logger.warning(
                    "ASR stream attempt %d/%d failed (call_id=%s, lang=%s): %s",
                    attempt + 1,
                    self.max_retries,
                    call_id,
                    self.language_code,
                    exc,
                )
                if attempt < self.max_retries - 1:
                    await asyncio.sleep(0.5 * (2**attempt))

        logger.error("ASR stream exhausted retries (call_id=%s): %s", call_id, last_error)
        yield {
            "error": f"AWS Transcribe unavailable: {last_error}",
            "code": "asr_failed",
            "retryable": True,
            "is_final": True,
        }

    async def _start_stream_transcription(self, audio_stream: AsyncGenerator[bytes, None]):
        """Start an AWS Transcribe streaming session (mockable in tests)."""
        loop = asyncio.get_running_loop()
        chunks = []
        async for chunk in audio_stream:
            if chunk:
                chunks.append(chunk)
            if len(chunks) >= 1:
                break

        def _call():
            return self.transcribe_client.start_stream_transcription(
                LanguageCode=self.language_code,
                MediaSampleRateHertz=self.sample_rate,
                MediaEncoding="pcm",
                AudioStream=self._event_stream_generator(chunks),
            )

        response = await loop.run_in_executor(None, _call)
        return response["TranscriptResultStream"]

    @staticmethod
    def _event_stream_generator(chunks):
        for chunk in chunks:
            yield {"AudioEvent": {"AudioChunk": chunk}}
