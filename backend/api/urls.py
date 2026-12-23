"""URL routing for API endpoints."""

from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView
from . import admin_views, views

urlpatterns = [
    path("health/", views.HealthCheckView.as_view(), name="health"),
    path("auth/register", views.RegisterView.as_view(), name="register"),
    path("auth/login", views.LoginView.as_view(), name="login"),
    path("auth/refresh", TokenRefreshView.as_view(), name="token_refresh"),
    path("users/me", views.MeView.as_view(), name="me"),
    path("users/guardrails", views.GuardrailSettingsView.as_view(), name="guardrails"),
    path("users/glossary", views.GlossaryView.as_view(), name="glossary"),
    path("users/glossary/<int:term_id>", views.GlossaryTermDetailView.as_view(), name="glossary_detail"),
    path("users/voice-sample", views.VoiceSampleView.as_view(), name="voice_sample"),
    path("translate", views.TranslationView.as_view(), name="translate"),
    path("guardrails/check", views.GuardrailCheckView.as_view(), name="guardrail_check"),
    path(
        "guardrails/approve/<int:action_id>",
        views.GuardrailApprovalView.as_view(),
        name="guardrail_approve",
    ),
    path("tts", views.TTSView.as_view(), name="tts"),
    path("calls/<uuid:call_id>/", views.CallDetailView.as_view(), name="call_detail"),
    path("calls/<uuid:call_id>/stop", views.CallStopView.as_view(), name="call_stop"),
    path("calls/<uuid:call_id>/transcript", views.CallTranscriptView.as_view(), name="call_transcript"),
    path("calls/<uuid:call_id>/notes", views.CallNotesView.as_view(), name="call_notes"),
    path("calls/<uuid:call_id>/sync-notion", views.CallSyncNotionView.as_view(), name="call_sync_notion"),
    path("metrics/", views.MetricsView.as_view(), name="metrics"),
    path("admin/overview/", admin_views.AdminOverviewView.as_view(), name="admin_overview"),
    path("admin/users/", admin_views.AdminUsersView.as_view(), name="admin_users"),
    path("admin/users/<int:user_id>/role/", admin_views.AdminUserRoleUpdateView.as_view(), name="admin_user_role"),
    path("admin/rbac/matrix/", admin_views.AdminRBACMatrixView.as_view(), name="admin_rbac_matrix"),
    path("admin/audit-logs/", admin_views.AdminAuditLogsView.as_view(), name="admin_audit_logs"),
    path("admin/calls/", admin_views.AdminCallsView.as_view(), name="admin_calls"),
    path(
        "admin/guardrails/approve/<int:action_id>/",
        admin_views.AdminGuardrailDecisionView.as_view(),
        name="admin_guardrail_approve",
    ),
]
