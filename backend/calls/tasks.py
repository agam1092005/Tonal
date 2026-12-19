"""Celery tasks for async call processing."""

import logging

from celery import shared_task

from calls.models import Call, MeetingNote
from calls.services.notes import MeetingNoteGenerator
from calls.services.notion import NotionSyncService
from calls.services.speaker_embedding import SpeakerEmbeddingService
from core.models import User, VoiceProfile

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, default_retry_delay=10)
def extract_voice_embedding(self, user_id, audio_path):
    """Extract speaker embedding from a user's voice sample and store it on VoiceProfile."""
    logger.info("Extracting voice embedding for user %s from %s", user_id, audio_path)
    try:
        service = SpeakerEmbeddingService()
        embedding = service.extract_embedding(audio_path)

        user = User.objects.get(id=user_id)
        profile, _ = VoiceProfile.objects.get_or_create(user=user)
        profile.audio_sample_path = audio_path
        if embedding is not None:
            profile.embedding_vector = embedding
        profile.save()

        return {
            "status": "completed" if embedding is not None else "skipped_no_ml_deps",
            "user_id": user_id,
            "audio_path": audio_path,
            "embedding_dim": len(embedding) if embedding is not None else 0,
        }
    except Exception as exc:
        logger.exception("Voice embedding extraction failed for user %s: %s", user_id, exc)
        raise self.retry(exc=exc)


@shared_task(bind=True, max_retries=1, default_retry_delay=5)
def generate_meeting_notes(self, call_id):
    """Generate a PII-masked MeetingNote draft after a call ends."""
    call = Call.objects.get(id=call_id)
    note = MeetingNoteGenerator(call=call).generate_and_save()
    return {"status": "generated", "call_id": str(call.id), "note_id": note.id}


@shared_task(bind=True, max_retries=3, default_retry_delay=10)
def sync_meeting_note_to_notion(self, note_id):
    """Sync an approved MeetingNote to Notion."""
    note = MeetingNote.objects.get(id=note_id)
    try:
        return NotionSyncService().sync_note(note)
    except PermissionError:
        raise
    except Exception as exc:
        logger.exception("Notion sync task failed for note %s: %s", note_id, exc)
        raise self.retry(exc=exc)
