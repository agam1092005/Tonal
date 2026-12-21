"""Text-to-Speech service backed by Google Cloud TTS with streaming chunk output."""

import logging
import time
from typing import Iterator, Optional

logger = logging.getLogger(__name__)

# Natural Neural2 voices keyed by (language_code, gender)
VOICE_MAP = {
    ("en-US", "male"): "en-US-Neural2-D",
    ("en-US", "female"): "en-US-Neural2-C",
    ("en-IN", "male"): "en-IN-Neural2-B",
    ("en-IN", "female"): "en-IN-Neural2-A",
    ("hi-IN", "male"): "hi-IN-Neural2-B",
    ("hi-IN", "female"): "hi-IN-Neural2-A",
}

DEFAULT_CHUNK_SIZE = 1024


class TTSService:
    """Synthesizes natural speech using Google Cloud Text-to-Speech (LINEAR16, 16kHz)."""

    def __init__(
        self,
        language_code: str = "en-US",
        voice_gender: str = "male",
        speaking_rate: float = 1.05,
        client=None,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
    ):
        supported_langs = {lang for lang, _ in VOICE_MAP}
        self.language_code = language_code if language_code in supported_langs else "en-US"
        self.voice_gender = "female" if str(voice_gender).lower() == "female" else "male"
        self.speaking_rate = speaking_rate
        self._client = client
        self.chunk_size = chunk_size

    @property
    def client(self):
        if self._client is None:
            from google.cloud import texttospeech

            self._client = texttospeech.TextToSpeechClient()
        return self._client

    def synthesize(self, text: str, user_id: Optional[int] = None) -> bytes:
        """Synthesize text to 16-bit PCM (LINEAR16, 16kHz) audio bytes."""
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

    def synthesize_streaming(self, text: str, user_id: Optional[int] = None) -> Iterator[bytes]:
        """Yield synthesized audio bytes in fixed-size chunks for streaming responses."""
        audio_content = self.synthesize(text, user_id=user_id)
        for i in range(0, len(audio_content), self.chunk_size):
            yield audio_content[i : i + self.chunk_size]
