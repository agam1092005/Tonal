"""API serializers for Tonal backend."""

from rest_framework import serializers
from core.models import User, GuardrailSettings, VoiceProfile


class UserRegistrationSerializer(serializers.ModelSerializer):
    """Serializer for user registration."""
    password = serializers.CharField(write_only=True, min_length=8)
    
    class Meta:
        model = User
        fields = ('id', 'email', 'username', 'password')
    
    def create(self, validated_data):
        user = User.objects.create_user(
            email=validated_data['email'],
            username=validated_data['username'],
            password=validated_data['password']
        )
        # Auto-create related models
        GuardrailSettings.objects.create(user=user)
        VoiceProfile.objects.create(user=user)
        return user


class UserSerializer(serializers.ModelSerializer):
    """Serializer for user detail."""
    class Meta:
        model = User
        fields = ('id', 'email', 'username', 'created_at')
        read_only_fields = ('id', 'created_at')


class GuardrailSettingsSerializer(serializers.ModelSerializer):
    """Serializer for guardrail settings."""
    class Meta:
        model = GuardrailSettings
        fields = ('sensitive_data_enabled', 'register_enabled', 'profanity_enabled', 'hold_timeout_seconds')


class VoiceSampleSerializer(serializers.Serializer):
    """Serializer for voice sample upload."""
    audio_file = serializers.FileField()
