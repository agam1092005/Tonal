"""Streaming Automatic Speech Recognition (ASR) service via AWS Transcribe Streaming."""

import asyncio
import logging
import os
import time
from typing import AsyncGenerator, Optional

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
DEFAULT_MAX_RETRIES = 2


class ASRService:
    """Streams 16-bit PCM (16kHz) audio to AWS Transcribe HTTP/2 Streaming and yields transcripts."""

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

    async def transcribe_stream(
        self,
        audio_stream: AsyncGenerator[bytes, None],
        call_id: Optional[str] = None,
    ) -> AsyncGenerator[dict, None]:
        """Stream audio chunks and yield normalized transcript dictionaries."""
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
                        end_time = result.get("EndTime")
                        result_id = result.get("ResultId")
                        for alt in result.get("Alternatives", []):
                            text = (alt.get("Transcript") or "").strip()
                            if not text:
                                continue
                            confidence = alt.get("Confidence")
                            stable_text = alt.get("StableText")
                            latency_ms = round((time.monotonic() - start) * 1000, 2)
                            yield {
                                "result_id": result_id,
                                "timestamp": timestamp,
                                "end_time": end_time,
                                "text": text,
                                "stable_text": stable_text,
                                "confidence": confidence,
                                "is_final": is_final,
                                "latency_ms": latency_ms,
                            }
                return
            except asyncio.CancelledError:
                raise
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
        """Start a real HTTP/2 AWS Transcribe streaming session using amazon-transcribe."""
        from amazon_transcribe.client import TranscribeStreamingClient  # type: ignore[import-not-found]
        from amazon_transcribe.handlers import TranscriptResultStreamHandler  # type: ignore[import-not-found]
        from amazon_transcribe.model import TranscriptEvent  # type: ignore[import-not-found]

        region = os.environ.get("AWS_REGION", "us-east-1")
        client = self._transcribe_client or TranscribeStreamingClient(region=region)

        try:
            stream = await client.start_stream_transcription(
                language_code=self.language_code,
                media_sample_rate_hz=self.sample_rate,
                media_encoding="pcm",
                enable_partial_results_stabilization=True,
                partial_results_stability="high",
            )
        except TypeError:
            stream = await client.start_stream_transcription(
                language_code=self.language_code,
                media_sample_rate_hz=self.sample_rate,
                media_encoding="pcm",
            )

        event_queue: asyncio.Queue = asyncio.Queue()

        class _QueueHandler(TranscriptResultStreamHandler):
            async def handle_transcript_event(self, transcript_event: TranscriptEvent):
                results = []
                for r in transcript_event.transcript.results:
                    alts = []
                    for alt in r.alternatives:
                        items = getattr(alt, "items", None) or []
                        stable_tokens = []
                        confidences = []
                        seen_unstable = False
                        for item in items:
                            conf = getattr(item, "confidence", None)
                            if conf is not None:
                                confidences.append(float(conf))
                            if not seen_unstable and getattr(item, "stable", False):
                                content = getattr(item, "content", "") or ""
                                item_type = getattr(item, "item_type", "")
                                if item_type == "punctuation" and stable_tokens:
                                    stable_tokens[-1] += content
                                elif content:
                                    stable_tokens.append(content)
                            else:
                                seen_unstable = True
                        avg_conf = round(sum(confidences) / len(confidences), 3) if confidences else None
                        stable_text = " ".join(stable_tokens).strip() or None
                        alts.append(
                            {
                                "Transcript": alt.transcript,
                                "Confidence": avg_conf,
                                "StableText": stable_text,
                            }
                        )
                    results.append(
                        {
                            "ResultId": getattr(r, "result_id", None),
                            "StartTime": r.start_time or 0.0,
                            "EndTime": getattr(r, "end_time", None),
                            "IsPartial": r.is_partial,
                            "Alternatives": alts,
                        }
                    )
                await event_queue.put({"TranscriptEvent": {"Transcript": {"Results": results}}})

        async def write_chunks():
            try:
                async for chunk in audio_stream:
                    if chunk:
                        await stream.input_stream.send_audio_event(audio_chunk=chunk)
            finally:
                await stream.input_stream.end_stream()

        handler = _QueueHandler(stream.output_stream)

        async def pump_events():
            try:
                await handler.handle_events()
            finally:
                await event_queue.put(None)

        writer = asyncio.create_task(write_chunks())
        reader = asyncio.create_task(pump_events())

        async def _iter_events():
            try:
                while True:
                    item = await event_queue.get()
                    if item is None:
                        break
                    yield item
            finally:
                writer.cancel()
                reader.cancel()

        return _iter_events()
