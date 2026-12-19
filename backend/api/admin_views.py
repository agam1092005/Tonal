"""RBAC-protected Admin Console REST API endpoints for Tonal AI."""

import os

from django.db import connection
from django.db.models import Count
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from calls.models import Call, GuardrailAction, MeetingNote, Transcription
from calls.services.guardrails import SensitiveDataDetector
from core.models import User, VoiceProfile
from core.rbac import ROLES, get_matrix_payload, require_rbac


class AdminOverviewView(APIView):
    """System-wide operational KPIs, health, and Blue-Green deployment slot status."""

    permission_classes = [IsAuthenticated, require_rbac("view_dashboard")]

    def get(self, request):
        total_users = User.objects.count()
        total_calls = Call.objects.count()
        active_calls = Call.objects.filter(status="active").count()
        completed_calls = Call.objects.filter(status="ended").count()
        total_turns = Transcription.objects.count()
        pending_holds = GuardrailAction.objects.filter(action_type="hold", user_approved=False).count()
        total_holds = GuardrailAction.objects.filter(action_type="hold").count()
        sanitizations = GuardrailAction.objects.filter(action_type="sanitize").count()
        approved_notes = MeetingNote.objects.filter(approval_status="approved").count()
        synced_notes = MeetingNote.objects.exclude(notion_page_id__isnull=True).exclude(notion_page_id="").count()

        total_chars = sum(len(t.translated_text or "") for t in Transcription.objects.only("translated_text"))
        estimated_cost_usd = round((total_chars / 1_000_000) * 19.0, 4)

        try:
            connection.ensure_connection()
            db_status = "connected"
        except Exception:
            db_status = "error"

        return Response(
            {
                "user_role": request.user.effective_role,
                "kpis": {
                    "total_users": total_users,
                    "active_calls": active_calls,
                    "completed_calls": completed_calls,
                    "total_calls": total_calls,
                    "total_turns": total_turns,
                    "pending_holds": pending_holds,
                    "total_holds": total_holds,
                    "sanitizations": sanitizations,
                    "approved_notes": approved_notes,
                    "synced_notes": synced_notes,
                    "estimated_cost_usd": estimated_cost_usd,
                },
                "health": {
                    "db": db_status,
                    "deployment_color": os.environ.get("DEPLOYMENT_COLOR", "blue"),
                },
            }
        )


class AdminUsersView(APIView):
    """List users with RBAC roles, voice profile state, and call counts."""

    permission_classes = [IsAuthenticated, require_rbac("manage_users")]

    def get(self, request):
        users = User.objects.all().annotate(call_count=Count("call")).order_by("-created_at")
        voice_user_ids = set(
            VoiceProfile.objects.exclude(audio_sample_path__isnull=True)
            .exclude(audio_sample_path="")
            .values_list("user_id", flat=True)
        )
        return Response(
            {
                "users": [
                    {
                        "id": u.id,
                        "email": u.email,
                        "username": u.username,
                        "role": u.effective_role,
                        "is_active": u.is_active,
                        "has_voice_profile": u.id in voice_user_ids,
                        "call_count": u.call_count,
                        "created_at": u.created_at.isoformat(),
                    }
                    for u in users
                ]
            }
        )


class AdminUserRoleUpdateView(APIView):
    """Update a user's RBAC role or active status."""

    permission_classes = [IsAuthenticated, require_rbac("manage_roles")]

    def patch(self, request, user_id):
        target = get_object_or_404(User, id=user_id)
        if "role" in request.data:
            new_role = request.data["role"]
            if new_role not in ROLES:
                return Response(
                    {"error": f"Invalid role. Allowed: {', '.join(ROLES)}"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            target.role = new_role
        if "is_active" in request.data:
            target.is_active = bool(request.data["is_active"])
        target.save()
        return Response(
            {
                "id": target.id,
                "email": target.email,
                "role": target.effective_role,
                "is_active": target.is_active,
            }
        )


class AdminRBACMatrixView(APIView):
    """Expose the canonical role × permission matrix for the console."""

    permission_classes = [IsAuthenticated, require_rbac("view_dashboard")]

    def get(self, request):
        return Response(get_matrix_payload())


class AdminAuditLogsView(APIView):
    """Inspect PII-masked guardrail audit logs with optional filters."""

    permission_classes = [IsAuthenticated, require_rbac("view_audit_logs")]

    def get(self, request):
        qs = GuardrailAction.objects.select_related("call", "call__user").order_by("-created_at")
        action_type = request.query_params.get("action_type")
        if action_type in ("hold", "sanitize", "rephrase"):
            qs = qs.filter(action_type=action_type)
        approved = request.query_params.get("approved")
        if approved in ("true", "false"):
            qs = qs.filter(user_approved=(approved == "true"))

        masker = SensitiveDataDetector()
        logs = [
            {
                "id": act.id,
                "call_id": str(act.call_id),
                "user_email": act.call.user.email,
                "action_type": act.action_type,
                "reason": act.reason,
                "original_masked": masker.mask(act.original_text),
                "result_masked": masker.mask(act.result_text),
                "user_approved": act.user_approved,
                "created_at": act.created_at.isoformat(),
            }
            for act in qs[:100]
        ]
        return Response({"logs": logs})


class AdminCallsView(APIView):
    """List call sessions across the organization."""

    permission_classes = [IsAuthenticated, require_rbac("view_calls")]

    def get(self, request):
        calls = (
            Call.objects.select_related("user")
            .annotate(
                turn_count=Count("transcriptions", distinct=True),
                hold_count=Count("guardrail_actions", distinct=True),
            )
            .order_by("-start_time")[:100]
        )
        notes_map = {
            n.call_id: (n.approval_status, n.notion_page_id)
            for n in MeetingNote.objects.filter(call_id__in=[c.id for c in calls])
        }
        return Response(
            {
                "calls": [
                    {
                        "id": str(c.id),
                        "user_email": c.user.email,
                        "source_language": c.source_language,
                        "target_language": c.target_language,
                        "status": c.status,
                        "turn_count": c.turn_count,
                        "hold_count": c.hold_count,
                        "note_status": notes_map.get(c.id, ("none", None))[0],
                        "notion_page_id": notes_map.get(c.id, ("none", None))[1],
                        "start_time": c.start_time.isoformat(),
                        "end_time": c.end_time.isoformat() if c.end_time else None,
                    }
                    for c in calls
                ]
            }
        )


class AdminGuardrailDecisionView(APIView):
    """Approve or block a guardrail hold from the admin console."""

    permission_classes = [IsAuthenticated, require_rbac("approve_holds")]

    def post(self, request, action_id):
        action = get_object_or_404(GuardrailAction, id=action_id)
        approved = bool(request.data.get("approved", True))
        action.user_approved = approved
        action.save(update_fields=["user_approved"])
        return Response({"id": action.id, "user_approved": action.user_approved})
