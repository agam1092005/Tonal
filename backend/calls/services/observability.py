"""System and per-user observability metrics aggregation."""

from calls.models import Call, GuardrailAction, MeetingNote, Transcription


def collect_metrics(user) -> dict:
    """Return operational metrics scoped to the authenticated user."""
    calls_qs = Call.objects.filter(user=user)
    trans_qs = Transcription.objects.filter(call__user=user)
    guard_qs = GuardrailAction.objects.filter(call__user=user)
    notes_qs = MeetingNote.objects.filter(call__user=user)

    total_calls = calls_qs.count()
    completed_calls = calls_qs.filter(status="ended").count()
    total_transcriptions = trans_qs.count()
    holds = guard_qs.filter(action_type="hold").count()
    sanitizations = guard_qs.filter(action_type="sanitize").count()
    rephrases = guard_qs.filter(action_type="rephrase").count()
    approved_notes = notes_qs.filter(approval_status="approved").count()
    synced_notes = notes_qs.exclude(notion_page_id__isnull=True).exclude(notion_page_id="").count()

    # Lightweight unit-economics estimate based on transcript volume
    total_chars = sum(len(t.translated_text or "") for t in trans_qs.only("translated_text"))
    estimated_cost_usd = round((total_chars / 1_000_000) * 19.0, 6)  # ~$15 translate + $4 TTS / 1M chars

    return {
        "calls": {
            "total": total_calls,
            "completed": completed_calls,
            "active": total_calls - completed_calls,
        },
        "transcriptions": {
            "total_turns": total_transcriptions,
            "total_translated_chars": total_chars,
        },
        "guardrails": {
            "holds": holds,
            "sanitizations": sanitizations,
            "rephrases": rephrases,
        },
        "notes": {
            "total": notes_qs.count(),
            "approved": approved_notes,
            "synced_to_notion": synced_notes,
        },
        "unit_economics": {
            "estimated_cost_usd": estimated_cost_usd,
        },
    }
