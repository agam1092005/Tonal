"""Translation service with AWS Translate, Redis caching, and OPUS MT fallback."""

import logging
import os
import time
from hashlib import sha256
from typing import Optional

import boto3
import redis
from django.conf import settings

logger = logging.getLogger(__name__)

LANG_CODE_MAP = {
    "en": "en",
    "en-US": "en",
    "en-IN": "en",
    "hi": "hi",
    "hi-IN": "hi",
    "hin": "hi",
}

OPUS_MODEL_MAP = {
    ("en", "hi"): "Helsinki-NLP/opus-mt-en-hi",
    ("hi", "en"): "Helsinki-NLP/opus-mt-hi-en",
}

DEFAULT_CACHE_TTL_SECONDS = 2592000  # 30 days


class TranslationService:
    """Translates text between supported languages with caching and fallback."""

    def __init__(
        self,
        source_lang: str = "en",
        target_lang: str = "hi",
        translate_client=None,
        redis_client=None,
        cache_ttl: int = DEFAULT_CACHE_TTL_SECONDS,
        max_retries: int = 1,
    ):
        self.source_lang = self._map_lang_code(source_lang)
        self.target_lang = self._map_lang_code(target_lang)
        self.cache_ttl = cache_ttl
        self.max_retries = max_retries
        self._translate_client = translate_client
        self._redis_client = redis_client
        self._fallback_pipelines = {}

    @property
    def translate_client(self):
        if self._translate_client is None:
            region = os.environ.get("AWS_REGION", "us-east-1")
            self._translate_client = boto3.client("translate", region_name=region)
        return self._translate_client

    @property
    def redis_client(self):
        if self._redis_client is None:
            self._redis_client = redis.from_url(
                settings.REDIS_URL,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
        return self._redis_client

    def _map_lang_code(self, lang: str) -> str:
        return LANG_CODE_MAP.get(lang, lang)

    def _build_cache_key(self, text: str) -> str:
        digest = sha256(text.encode("utf-8")).hexdigest()
        return f"trans:{self.source_lang}:{self.target_lang}:{digest}"

    def _get_cached(self, cache_key: str) -> Optional[str]:
        try:
            cached = self.redis_client.get(cache_key)
            if cached:
                return cached.decode("utf-8") if isinstance(cached, bytes) else str(cached)
        except Exception as exc:
            logger.warning("Translation cache read failed: %s", exc)
        return None

    def _set_cached(self, cache_key: str, value: str) -> None:
        try:
            self.redis_client.setex(cache_key, self.cache_ttl, value.encode("utf-8"))
        except Exception as exc:
            logger.warning("Translation cache write failed: %s", exc)

    def translate_with_metadata(self, text: str) -> dict:
        """Translate text and return result alongside provider/cache/latency metadata."""
        start = time.monotonic()
        if not text or not text.strip():
            return {
                "translated": text,
                "provider": "noop",
                "cached": False,
                "latency_ms": 0.0,
            }

        if self.source_lang == self.target_lang:
            return {
                "translated": text,
                "provider": "passthrough",
                "cached": False,
                "latency_ms": round((time.monotonic() - start) * 1000, 2),
            }

        cache_key = self._build_cache_key(text)
        cached = self._get_cached(cache_key)
        if cached is not None:
            latency_ms = round((time.monotonic() - start) * 1000, 2)
            logger.debug("Translation cache hit (%s->%s, %.2fms)", self.source_lang, self.target_lang, latency_ms)
            return {
                "translated": cached,
                "provider": "cache",
                "cached": True,
                "latency_ms": latency_ms,
            }

        result = None
        provider = "aws_translate"
        last_error = None

        for attempt in range(self.max_retries + 1):
            try:
                response = self.translate_client.translate_text(
                    Text=text,
                    SourceLanguageCode=self.source_lang,
                    TargetLanguageCode=self.target_lang,
                )
                result = response["TranslatedText"]
                break
            except Exception as exc:
                last_error = exc
                logger.warning(
                    "AWS Translate attempt %d/%d failed (%s->%s): %s",
                    attempt + 1,
                    self.max_retries + 1,
                    self.source_lang,
                    self.target_lang,
                    exc,
                )

        if result is None:
            logger.warning("Falling back to Helsinki-NLP OPUS MT after error: %s", last_error)
            try:
                result = self._fallback_translate(text)
                provider = "opus_mt"
            except Exception as fallback_exc:
                logger.error("Fallback translation failed, returning original text: %s", fallback_exc)
                result = text
                provider = "original_fallback"

        if provider in ("aws_translate", "opus_mt"):
            self._set_cached(cache_key, result)

        latency_ms = round((time.monotonic() - start) * 1000, 2)
        logger.info(
            "Translated %d chars (%s->%s) via %s in %.2fms",
            len(text),
            self.source_lang,
            self.target_lang,
            provider,
            latency_ms,
        )
        return {
            "translated": result,
            "provider": provider,
            "cached": False,
            "latency_ms": latency_ms,
        }

    def translate(self, text: str) -> str:
        """Translate text and return only the translated string."""
        return self.translate_with_metadata(text)["translated"]

    def _fallback_translate(self, text: str) -> str:
        """Translate using local Helsinki-NLP OPUS MT model (lazy-loaded)."""
        pair = (self.source_lang, self.target_lang)
        model_name = OPUS_MODEL_MAP.get(pair)
        if not model_name:
            raise ValueError(f"No OPUS MT fallback model configured for {self.source_lang}->{self.target_lang}")

        if pair not in self._fallback_pipelines:
            from transformers import pipeline

            task_name = f"translation_{self.source_lang}_to_{self.target_lang}"
            self._fallback_pipelines[pair] = pipeline(task_name, model=model_name)

        output = self._fallback_pipelines[pair](text)
        return output[0]["translation_text"]
