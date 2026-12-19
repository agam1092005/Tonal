"""Post-call meeting note generation with heuristic decision & follow-up extraction."""

import logging
from typing import List, Optional

from calls.models import Call, GuardrailAction, MeetingNote, Transcription
from calls.services.guardrails import SensitiveDataDetector

logger = logging.getLogger(__name__)

DECISION_KEYWORDS = ("agree", "agreed", "decided", "decision", "confirmed", "approved", "we will", "let's go with")
FOLLOWUP_KEYWORDS = ("action item", "todo", "to-do", "follow up", "follow-up", "next step", "schedule", "send me")


class MeetingNoteGenerator:
    """Generates structured, PII-masked meeting note drafts from a Call's transcriptions."""

    def __init__(self, call: Optional[Call] = None, transcript: Optional[List[dict]] = None):
        self.call = call
        self.masker = SensitiveDataDetector()
        self.transcript = transcript if transcript is not None else self._load_transcript()

    def _load_transcript(self) -> List[dict]:
        if self.call is None:
            return []
        records = Transcription.objects.filter(call=self.call, is_final=True).order_by("timestamp")
        return [
            {
                "speaker": self.call.user.email,
                "original": rec.original_text,
                "translated": rec.translated_text,
                "text": rec.original_text,
                "timestamp": rec.timestamp.isoformat(),
                "confidence": rec.confidence,
            }
            for rec in records
        ]

    def extract_decisions(self) -> List[dict]:
        """Extract key decisions using keyword heuristics."""
        decisions = []
        for turn in self.transcript:
            lowered = (turn.get("text") or "").lower()
            if any(kw in lowered for kw in DECISION_KEYWORDS):
                decisions.append(
                    {
                        "text": self.masker.mask(turn["text"]),
                        "speaker": turn.get("speaker", "unknown"),
                        "timestamp": turn.get("timestamp"),
                    }
                )
        return decisions

    def extract_follow_ups(self) -> List[dict]:
        """Extract actionable follow-up items using keyword heuristics."""
        follow_ups = []
        for turn in self.transcript:
            lowered = (turn.get("text") or "").lower()
            if any(kw in lowered for kw in FOLLOWUP_KEYWORDS):
                follow_ups.append(
                    {
                        "text": self.masker.mask(turn["text"]),
                        "assignee": turn.get("speaker", "unassigned"),
                        "timestamp": turn.get("timestamp"),
                        "completed": False,
                    }
                )
        return follow_ups

    def build_masked_audit_trail(self) -> List[dict]:
        """Return PII-masked guardrail audit trail for the call."""
        if self.call is None:
            return []
        actions = GuardrailAction.objects.filter(call=self.call).order_by("created_at")
        return [
            {
                "id": act.id,
                "action_type": act.action_type,
                "reason": act.reason,
                "original_masked": self.masker.mask(act.original_text),
                "result_masked": self.masker.mask(act.result_text),
                "user_approved": act.user_approved,
                "created_at": act.created_at.isoformat(),
            }
            for act in actions
        ]

    def generate(self) -> dict:
        """Build structured meeting note payload."""
        masked_transcript = [
            {
                **turn,
                "original": self.masker.mask(turn.get("original", turn.get("text", ""))),
                "translated": self.masker.mask(turn.get("translated", "")),
                "text": self.masker.mask(turn.get("text", "")),
            }
            for turn in self.transcript
        ]
        return {
            "transcript": masked_transcript,
            "decisions": self.extract_decisions(),
            "follow_ups": self.extract_follow_ups(),
            "audit_trail": self.build_masked_audit_trail(),
        }

    def generate_and_save(self) -> MeetingNote:
        """Generate notes and persist them as a pending MeetingNote draft."""
        if self.call is None:
            raise ValueError("Call is required to persist MeetingNote")
        payload = self.generate()
        note, _ = MeetingNote.objects.update_or_create(
            call=self.call,
            defaults={
                "transcript_json": payload["transcript"],
                "decisions": payload["decisions"],
                "follow_ups": payload["follow_ups"],
                "approval_status": "pending",
            },
        )
        logger.info(
            "Generated MeetingNote draft for call=%s (turns=%d, decisions=%d, follow_ups=%d)",
            self.call.id,
            len(payload["transcript"]),
            len(payload["decisions"]),
            len(payload["follow_ups"]),
        )
        return note
