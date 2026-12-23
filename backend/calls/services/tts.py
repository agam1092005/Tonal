"""Text-to-Speech service backed by ElevenLabs v4 Turbo (129 langs + IVC) with GCP Neural2 fallback."""

import logging
import os
import time
from typing import Iterator, Optional

import httpx

logger = logging.getLogger(__name__)

# Google Cloud Neural2 fallback voices keyed by (language_code, gender)
VOICE_MAP = {
    ("en-US", "male"): "en-US-Neural2-D",
    ("en-US", "female"): "en-US-Neural2-C",
    ("en-IN", "male"): "en-IN-Neural2-B",
    ("en-IN", "female"): "en-IN-Neural2-A",
    ("hi-IN", "male"): "hi-IN-Neural2-B",
    ("hi-IN", "female"): "hi-IN-Neural2-A",
}

# ElevenLabs premade fallback voices (used when user has not uploaded a voice clone sample)
ELEVENLABS_DEFAULT_VOICES = {
    "male": "CwhRBWXzGAHq8TQ4Fs17",  # Roger
    "female": "EXAVITQu4vr4xnSDxMaL",  # Sarah
}

ELEVENLABS_BASE_URL = "https://api.elevenlabs.io/v1"
DEFAULT_ELEVENLABS_MODEL = "eleven_v4_turbo"
DEFAULT_CHUNK_SIZE = 1024
STREAM_CHUNK_SIZE = 8192

_shared_httpx_client: Optional[httpx.Client] = None


def _get_httpx_client() -> httpx.Client:
    """Reuse a persistent HTTP/1.1 keep-alive connection to avoid per-turn TLS handshakes."""
    global _shared_httpx_client
    if _shared_httpx_client is None or _shared_httpx_client.is_closed:
        _shared_httpx_client = httpx.Client(timeout=httpx.Timeout(15.0, connect=5.0))
    return _shared_httpx_client


def clone_voice_elevenlabs(name: str, audio_path: str, api_key: Optional[str] = None) -> Optional[str]:
    """Create an ElevenLabs Instant Voice Clone from an uploaded audio sample.

    Returns the new `voice_id` string, or None if ElevenLabs is not configured or cloning fails.
    """
    key = api_key or os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if not key:
        return None
    try:
        with open(audio_path, "rb") as audio_file:
            resp = _get_httpx_client().post(
                f"{ELEVENLABS_BASE_URL}/voices/add",
                headers={"xi-api-key": key},
                data={"name": name, "description": "Tonal AI Instant Voice Clone"},
                files={"files": (os.path.basename(audio_path), audio_file, "audio/wav")},
                timeout=30.0,
            )
        if resp.status_code >= 400:
            logger.warning("ElevenLabs voice clone failed (HTTP %d): %s", resp.status_code, resp.text[:300])
            return None
        voice_id = resp.json().get("voice_id")
        if voice_id:
            logger.info("ElevenLabs Instant Voice Clone created (name=%s, voice_id=%s)", name, voice_id)
        return voice_id
    except Exception as exc:
        logger.warning("ElevenLabs voice clone error: %s", exc)
        return None


class TTSService:
    """Synthesizes natural speech (16kHz LINEAR16 PCM) via ElevenLabs v4 Turbo with GCP fallback."""

    def __init__(
        self,
        language_code: str = "en-US",
        voice_gender: str = "male",
        speaking_rate: float = 1.05,
        client=None,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        voice_id: Optional[str] = None,
        provider: Optional[str] = None,
    ):
        supported_langs = {lang for lang, _ in VOICE_MAP}
        self.language_code = language_code if language_code in supported_langs else "en-US"
        self.voice_gender = "female" if str(voice_gender).lower() == "female" else "male"
        self.speaking_rate = speaking_rate
        self._client = client
        self.chunk_size = chunk_size
        self.voice_id = voice_id
        self.elevenlabs_api_key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
        self.elevenlabs_model_id = os.environ.get("ELEVENLABS_MODEL_ID", DEFAULT_ELEVENLABS_MODEL).strip()
        # Use ElevenLabs when configured unless a test injects a mock Google client directly.
        if provider:
            self.provider = provider
        elif client is None and self.elevenlabs_api_key:
            self.provider = "elevenlabs"
        else:
            self.provider = "gcp"

    @property
    def client(self):
        if self._client is None:
            from google.cloud import texttospeech

            self._client = texttospeech.TextToSpeechClient()
        return self._client

    def warmup(self) -> None:
        if self.provider == "elevenlabs":
            _ = _get_httpx_client()
        else:
            _ = self.client

    def _resolve_elevenlabs_voice_id(self) -> str:
        if self.voice_id:
            return self.voice_id
        return ELEVENLABS_DEFAULT_VOICES.get(self.voice_gender, ELEVENLABS_DEFAULT_VOICES["male"])

    def _stream_elevenlabs(
        self,
        text: str,
        user_id: Optional[int] = None,
        speed: float = 1.0,
        style: float = 0.05,
    ) -> Iterator[bytes]:
        voice_id = self._resolve_elevenlabs_voice_id()
        start = time.monotonic()
        first_chunk_ms: Optional[float] = None
        total_bytes = 0

        url = f"{ELEVENLABS_BASE_URL}/text-to-speech/{voice_id}/stream?output_format=pcm_16000"
        payload = {
            "text": text,
            "model_id": self.elevenlabs_model_id,
            "voice_settings": {
                "stability": 0.45,
                "similarity_boost": 0.80,
                "style": round(max(0.0, min(0.5, style)), 2),
                "use_speaker_boost": True,
                "speed": round(max(0.90, min(1.18, speed)), 2),
            },
        }
        headers = {
            "xi-api-key": self.elevenlabs_api_key,
            "Content-Type": "application/json",
        }

        with _get_httpx_client().stream("POST", url, headers=headers, json=payload) as resp:
            if resp.status_code >= 400:
                body = resp.read().decode("utf-8", errors="ignore")[:300]
                raise RuntimeError(f"ElevenLabs HTTP {resp.status_code}: {body}")

            leftover = b""
            for raw_chunk in resp.iter_bytes(chunk_size=STREAM_CHUNK_SIZE):
                if not raw_chunk:
                    continue
                buf = leftover + raw_chunk
                # Keep PCM16 2-byte sample alignment across streamed chunks.
                if len(buf) % 2 == 1:
                    leftover = buf[-1:]
                    buf = buf[:-1]
                else:
                    leftover = b""
                if not buf:
                    continue
                if first_chunk_ms is None:
                    first_chunk_ms = round((time.monotonic() - start) * 1000, 1)
                total_bytes += len(buf)
                yield buf

        total_ms = round((time.monotonic() - start) * 1000, 1)
        logger.info(
            "ElevenLabs TTS streamed %d chars (model=%s, voice=%s, user_id=%s) -> %d bytes (TTFA=%sms, total=%sms)",
            len(text),
            self.elevenlabs_model_id,
            voice_id,
            user_id,
            total_bytes,
            first_chunk_ms,
            total_ms,
        )

    def _synthesize_gcp(self, text: str, user_id: Optional[int] = None) -> bytes:
        from google.cloud import texttospeech

        start = time.monotonic()
        voice_name = VOICE_MAP.get(
            (self.language_code, self.voice_gender),
            VOICE_MAP[("en-US", "male")],
        )

        voice = texttospeech.VoiceSelectionParams(
            language_code=self.language_code,
            name=voice_name,
        )
        audio_config = texttospeech.AudioConfig(
            audio_encoding=texttospeech.AudioEncoding.LINEAR16,
            sample_rate_hertz=16000,
            speaking_rate=self.speaking_rate,
            pitch=0.0,
        )
        request = texttospeech.SynthesizeSpeechRequest(
            input=texttospeech.SynthesisInput(text=text),
            voice=voice,
            audio_config=audio_config,
        )

        response = self.client.synthesize_speech(request=request)
        latency_ms = round((time.monotonic() - start) * 1000, 2)
        logger.info(
            "TTS synthesized %d chars (%s, %s, voice=%s, user_id=%s) -> %d bytes in %.2fms",
            len(text),
            self.language_code,
            self.voice_gender,
            voice_name,
            user_id,
            len(response.audio_content),
            latency_ms,
        )
        return response.audio_content

    def synthesize(
        self,
        text: str,
        user_id: Optional[int] = None,
        speed: float = 1.0,
        style: float = 0.05,
    ) -> bytes:
        """Synthesize text to 16-bit PCM (LINEAR16, 16kHz) audio bytes."""
        if self.provider == "elevenlabs":
            try:
                return b"".join(self._stream_elevenlabs(text, user_id=user_id, speed=speed, style=style))
            except Exception as exc:
                logger.warning("ElevenLabs TTS failed, falling back to GCP Neural2: %s", exc)
        return self._synthesize_gcp(text, user_id=user_id)

    def synthesize_streaming(
        self,
        text: str,
        user_id: Optional[int] = None,
        speed: float = 1.0,
        style: float = 0.05,
    ) -> Iterator[bytes]:
        """Yield synthesized PCM16 chunks in real time for low-TTFA streaming playback."""
        if self.provider == "elevenlabs":
            yielded_any = False
            try:
                for chunk in self._stream_elevenlabs(text, user_id=user_id, speed=speed, style=style):
                    yielded_any = True
                    yield chunk
                return
            except Exception as exc:
                if yielded_any:
                    logger.warning("ElevenLabs stream interrupted mid-utterance: %s", exc)
                    return
                logger.warning("ElevenLabs TTS stream failed, falling back to GCP Neural2: %s", exc)

        audio_content = self._synthesize_gcp(text, user_id=user_id)
        for i in range(0, len(audio_content), self.chunk_size):
            yield audio_content[i : i + self.chunk_size]
