"""Speaker embedding extraction service (lazy-loaded for slim backend containers)."""

import logging
import os
from typing import List, Optional

logger = logging.getLogger(__name__)

DEFAULT_MODEL_NAME = "speechbrain/spkrec-xvector-voxceleb"
DEFAULT_SAMPLE_RATE = 16000


class SpeakerEmbeddingService:
    """Extracts 512-dimensional speaker embeddings from uploaded WAV voice samples."""

    def __init__(self, model_name: str = DEFAULT_MODEL_NAME, model=None):
        self.model_name = model_name
        self._model = model

    @property
    def model(self):
        if self._model is None:
            from transformers import AutoModel

            self._model = AutoModel.from_pretrained(self.model_name)
        return self._model

    def extract_embedding(self, audio_path: str) -> Optional[List[float]]:
        """Extract speaker embedding vector as a list of floats.

        Returns None if the optional ML dependencies (`requirements-ml.txt`) are not installed.
        """
        if not os.path.exists(audio_path):
            raise FileNotFoundError(f"Voice sample not found: {audio_path}")

        try:
            import librosa
            import numpy as np
            import torch
        except ImportError as exc:
            logger.warning(
                "ML dependencies not installed (%s); install backend/requirements-ml.txt to enable embeddings.",
                exc,
            )
            return None

        waveform, _ = librosa.load(audio_path, sr=DEFAULT_SAMPLE_RATE)
        max_abs = float(np.max(np.abs(waveform))) if len(waveform) else 0.0
        if max_abs > 0:
            waveform = waveform / max_abs

        waveform_tensor = torch.FloatTensor(waveform).unsqueeze(0)
        with torch.no_grad():
            embedding = self.model(waveform_tensor)

        return embedding.squeeze(0).cpu().numpy().tolist()
