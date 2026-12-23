"""Core models for Tonal backend."""

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Custom user model with email as primary identifier and RBAC role."""

    ROLE_CHOICES = [
        ("owner", "Owner"),
        ("admin", "Admin"),
        ("reviewer", "Reviewer"),
        ("operator", "Operator"),
        ("viewer", "Viewer"),
    ]

    email = models.EmailField(unique=True)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default="operator")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]

    @property
    def effective_role(self) -> str:
        if self.is_superuser:
            return "owner"
        return self.role or "operator"

    def __str__(self):
        return self.email


class VoiceProfile(models.Model):
    """Stores user voice embeddings for speaker cloning."""

    user = models.OneToOneField(User, on_delete=models.CASCADE)
    embedding_vector = models.JSONField(null=True, blank=True)
    audio_sample_path = models.CharField(max_length=255, null=True, blank=True)
    elevenlabs_voice_id = models.CharField(max_length=128, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"VoiceProfile for {self.user.email}"


class GuardrailSettings(models.Model):
    """User-specific guardrail configuration."""

    user = models.OneToOneField(User, on_delete=models.CASCADE)
    sensitive_data_enabled = models.BooleanField(default=True)
    register_enabled = models.BooleanField(default=True)
    profanity_enabled = models.BooleanField(default=True)
    hold_timeout_seconds = models.IntegerField(default=30)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Guardrail settings"

    def __str__(self):
        return f"GuardrailSettings for {self.user.email}"


class GlossaryTerm(models.Model):
    """Per-user custom dictionary & pronunciation memory for brand names, acronyms, and jargon."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="glossary_terms")
    source_term = models.CharField(max_length=120)
    target_term = models.CharField(max_length=160)
    pronunciation_hint = models.CharField(max_length=160, blank=True, default="")
    case_sensitive = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "source_term")
        ordering = ["source_term"]

    def __str__(self):
        return f"{self.source_term} -> {self.target_term}"
