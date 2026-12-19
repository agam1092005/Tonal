"""Celery tasks for async processing."""

from celery import shared_task
import logging

logger = logging.getLogger(__name__)


@shared_task
def extract_voice_embedding(user_id: int, audio_sample_path: str):
    """
    Stub: extract voice embedding from audio sample.
    Real ML implementation deferred to Phase 2.
    """
    logger.info(f"[STUB] extract_voice_embedding called for user {user_id}, path={audio_sample_path}")
    return {"status": "stub", "user_id": user_id}
