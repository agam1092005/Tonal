"""Text-to-Speech service backed by Google Cloud TTS with streaming chunk output."""

import logging
import time
from typing import Iterator, Optional

logger = logging.getLogger(__name__)

VOICE_MAP = {
    "en-US": "en-US-Neural2-C",
    "en-IN": "en-IN-Neural2-B",
    "hi-IN": "hi-IN-Neural2-A",
}

DEFAULT_CHUNK_SIZE = 1024


class TTSService:
    """Synthesizes speech using Google Cloud Text-to-Speech (LINEAR16, 16kHz)."""

    def __init__(
        self,
        language_code: str = "en-US",
        client=None,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
    ):
        self.language_code = language_code if language_code in VOICE_MAP else "en-US"
        self._client = client
        self.chunk_size = chunk_size
        self.voices = dict(VOICE_MAP)

    @property
    def client(self):
        if self._client is None:
            from google.cloud import texttospeech

            self._client = texttospeech.TextToSpeechClient()
        return self._client

    def synthesize(self, text: str, user_id: Optional[int] = None) -> bytes:
        """Synthesize text to 16-bit PCM (LINEAR16, 16kHz) audio bytes.

        Note: `user_id` is reserved for future Coqui XTTS v2 speaker embedding cloning.
        """
        from google.cloud import texttospeech

        start = time.monotonic()
        voice_name = self.voices.get(self.language_code, VOICE_MAP["en-US"])

        voice = texttospeech.VoiceSelectionParams(
            language_code=self.language_code,
            name=voice_name,
            ssml_gender=texttospeech.SsmlVoiceGender.FEMALE,
        )
        audio_config = texttospeech.AudioConfig(
            audio_encoding=texttospeech.AudioEncoding.LINEAR16,
            sample_rate_hertz=16000,
            speaking_rate=1.0,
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
            "TTS synthesized %d chars (%s, voice=%s, user_id=%s) -> %d bytes in %.2fms",
            len(text),
            self.language_code,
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
