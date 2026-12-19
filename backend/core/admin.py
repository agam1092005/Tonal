"""Admin configuration for core app."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import User, VoiceProfile, GuardrailSettings


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ["email", "username", "is_staff", "created_at"]
    search_fields = ["email", "username"]
    ordering = ["-created_at"]


@admin.register(VoiceProfile)
class VoiceProfileAdmin(admin.ModelAdmin):
    list_display = ["user", "audio_sample_path", "created_at"]
    search_fields = ["user__email"]


@admin.register(GuardrailSettings)
class GuardrailSettingsAdmin(admin.ModelAdmin):
    list_display = ["user", "sensitive_data_enabled", "register_enabled", "profanity_enabled"]
    search_fields = ["user__email"]
