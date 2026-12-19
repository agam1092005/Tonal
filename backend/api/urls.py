"""URL routing for API endpoints."""

from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView
from . import views

urlpatterns = [
    path("health/", views.HealthCheckView.as_view(), name="health"),
    path("auth/register", views.RegisterView.as_view(), name="register"),
    path("auth/login", views.LoginView.as_view(), name="login"),
    path("auth/refresh", TokenRefreshView.as_view(), name="token_refresh"),
    path("users/me", views.MeView.as_view(), name="me"),
    path("users/guardrails", views.GuardrailSettingsView.as_view(), name="guardrails"),
    path("users/voice-sample", views.VoiceSampleView.as_view(), name="voice_sample"),
    path("translate", views.TranslationView.as_view(), name="translate"),
    path("guardrails/check", views.GuardrailCheckView.as_view(), name="guardrail_check"),
    path(
        "guardrails/approve/<int:action_id>",
        views.GuardrailApprovalView.as_view(),
        name="guardrail_approve",
    ),
    path("tts", views.TTSView.as_view(), name="tts"),
]
