"""API serializers for Tonal backend."""

from rest_framework import serializers
from core.models import GlossaryTerm, GuardrailSettings, User


class UserRegistrationSerializer(serializers.ModelSerializer):
    """Serializer for user registration."""

    password = serializers.CharField(write_only=True, min_length=8)

    class Meta:
        model = User
        fields = ("id", "email", "username", "password")

    def create(self, validated_data):
        # Signals will auto-create GuardrailSettings and VoiceProfile
        user = User.objects.create_user(
            email=validated_data["email"], username=validated_data["username"], password=validated_data["password"]
        )
        return user


class UserSerializer(serializers.ModelSerializer):
    """Serializer for user detail."""

    class Meta:
        model = User
        fields = ("id", "email", "username", "created_at")
        read_only_fields = ("id", "created_at")


class GuardrailSettingsSerializer(serializers.ModelSerializer):
    """Serializer for guardrail settings."""

    class Meta:
        model = GuardrailSettings
        fields = ("sensitive_data_enabled", "register_enabled", "profanity_enabled", "hold_timeout_seconds")


class VoiceSampleSerializer(serializers.Serializer):
    """Serializer for voice sample upload."""

    audio_file = serializers.FileField()


class GlossaryTermSerializer(serializers.ModelSerializer):
    """Serializer for custom dictionary and pronunciation memory entries."""

    class Meta:
        model = GlossaryTerm
        fields = ("id", "source_term", "target_term", "pronunciation_hint", "case_sensitive", "is_active", "created_at")
        read_only_fields = ("id", "created_at")

    def validate_source_term(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("source_term cannot be empty.")
        return cleaned

    def validate_target_term(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("target_term cannot be empty.")
        return cleaned
