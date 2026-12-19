"""Approval-gated Notion sync service with PII masking and retries."""

import logging
import os
import time
from typing import Optional

from calls.models import MeetingNote
from calls.services.guardrails import SensitiveDataDetector

logger = logging.getLogger(__name__)


class NotionSyncService:
    """Syncs approved MeetingNote records to a Notion database with PII masking."""

    def __init__(
        self,
        api_token: Optional[str] = None,
        database_id: Optional[str] = None,
        client=None,
        max_retries: int = 2,
    ):
        self.api_token = api_token or os.environ.get("NOTION_API_TOKEN", "")
        self.database_id = database_id or os.environ.get("NOTION_DATABASE_ID", "")
        self._client = client
        self.max_retries = max_retries
        self.masker = SensitiveDataDetector()

    @property
    def client(self):
        if self._client is None:
            from notion_client import Client

            if not self.api_token:
                raise ValueError("NOTION_API_TOKEN is not configured")
            self._client = Client(auth=self.api_token)
        return self._client

    def build_page_payload(self, note: MeetingNote) -> dict:
        """Build a PII-masked Notion page creation payload from a MeetingNote."""
        call = note.call
        title = f"Call - {call.start_time.strftime('%Y-%m-%d')} ({call.source_language}↔{call.target_language})"

        decisions_text = "\n".join(
            f"- {self.masker.mask(str(item.get('text', '')))}" for item in (note.decisions or [])
        )
        follow_ups_text = "\n".join(
            f"- [ ] {self.masker.mask(str(item.get('text', '')))}" for item in (note.follow_ups or [])
        )
        transcript_lines = [
            f"[{t.get('timestamp', '')}] {self.masker.mask(str(t.get('original', t.get('text', ''))))}"
            for t in (note.transcript_json or [])
        ]
        transcript_text = "\n".join(transcript_lines)[:1900]

        return {
            "parent": {"database_id": self.database_id},
            "properties": {
                "Name": {"title": [{"text": {"content": title}}]},
                "Language Pair": {
                    "rich_text": [{"text": {"content": f"{call.source_language}-{call.target_language}"}}]
                },
            },
            "children": [
                {
                    "object": "block",
                    "type": "heading_2",
                    "heading_2": {"rich_text": [{"text": {"content": "Key Decisions"}}]},
                },
                {
                    "object": "block",
                    "type": "paragraph",
                    "paragraph": {"rich_text": [{"text": {"content": decisions_text or "None recorded"}}]},
                },
                {
                    "object": "block",
                    "type": "heading_2",
                    "heading_2": {"rich_text": [{"text": {"content": "Follow-ups"}}]},
                },
                {
                    "object": "block",
                    "type": "paragraph",
                    "paragraph": {"rich_text": [{"text": {"content": follow_ups_text or "None recorded"}}]},
                },
                {
                    "object": "block",
                    "type": "heading_2",
                    "heading_2": {"rich_text": [{"text": {"content": "Transcript (PII Masked)"}}]},
                },
                {
                    "object": "block",
                    "type": "paragraph",
                    "paragraph": {"rich_text": [{"text": {"content": transcript_text or "Empty transcript"}}]},
                },
            ],
        }

    def sync_note(self, note: MeetingNote) -> dict:
        """Sync an approved MeetingNote to Notion and persist the returned page ID."""
        if note.approval_status != "approved":
            raise PermissionError("MeetingNote must be approved before syncing to Notion")

        payload = self.build_page_payload(note)
        last_error = None

        for attempt in range(self.max_retries + 1):
            try:
                page = self.client.pages.create(**payload)
                page_id = page.get("id", "")
                note.notion_page_id = page_id
                note.save(update_fields=["notion_page_id", "updated_at"])
                logger.info("Synced MeetingNote %s for call=%s to Notion page=%s", note.id, note.call_id, page_id)
                return {"notion_page_id": page_id, "status": "synced"}
            except Exception as exc:
                last_error = exc
                logger.warning("Notion sync attempt %d/%d failed: %s", attempt + 1, self.max_retries + 1, exc)
                if attempt < self.max_retries:
                    time.sleep(0.2 * (2**attempt))

        raise RuntimeError(f"Notion sync failed after retries: {last_error}")
