"""API views for Tonal backend."""

import os
from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework_simplejwt.views import TokenRefreshView
from rest_framework_simplejwt.tokens import RefreshToken
from django.contrib.auth import authenticate
from django.conf import settings
from django.db import connection
from channels.layers import get_channel_layer
from core.models import User, GuardrailSettings, VoiceProfile
from calls.tasks import extract_voice_embedding
from .serializers import (
    UserRegistrationSerializer,
    UserSerializer,
    GuardrailSettingsSerializer,
    VoiceSampleSerializer
)


class HealthCheckView(APIView):
    """Health check endpoint."""
    permission_classes = [AllowAny]
    
    def get(self, request):
        health_status = {'service': 'tonal-backend'}
        overall_status = 'ok'
        
        # Check database connection
        try:
            connection.ensure_connection()
            health_status['db'] = 'connected'
        except Exception as e:
            health_status['db'] = f'error: {str(e)}'
            overall_status = 'error'
        
        # Check Redis/Channels connection
        try:
            channel_layer = get_channel_layer()
            if channel_layer:
                health_status['redis'] = 'connected'
            else:
                health_status['redis'] = 'not configured'
        except Exception as e:
            health_status['redis'] = f'error: {str(e)}'
            overall_status = 'error'
        
        health_status['status'] = overall_status
        return Response(
            health_status,
            status=status.HTTP_200_OK if overall_status == 'ok' else status.HTTP_503_SERVICE_UNAVAILABLE
        )


class RegisterView(APIView):
    """User registration endpoint."""
    permission_classes = [AllowAny]
    
    def post(self, request):
        serializer = UserRegistrationSerializer(data=request.data)
        if serializer.is_valid():
            user = serializer.save()
            user_data = UserSerializer(user).data
            return Response(user_data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class LoginView(APIView):
    """User login endpoint - returns JWT tokens."""
    permission_classes = [AllowAny]
    
    def post(self, request):
        email = request.data.get('email')
        password = request.data.get('password')
        
        if not email or not password:
            return Response({
                'error': 'email and password required'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        # Use Django's authenticate to properly handle auth signals and backends
        # Pass email as username since User.USERNAME_FIELD = 'email'
        user = authenticate(request=request, username=email, password=password)
        
        if user is not None:
            refresh = RefreshToken.for_user(user)
            return Response({
                'access': str(refresh.access_token),
                'refresh': str(refresh),
            }, status=status.HTTP_200_OK)
        
        return Response({
            'error': 'Invalid credentials'
        }, status=status.HTTP_401_UNAUTHORIZED)


class MeView(APIView):
    """Get current user profile."""
    permission_classes = [IsAuthenticated]
    
    def get(self, request):
        serializer = UserSerializer(request.user)
        return Response(serializer.data)


class GuardrailSettingsView(APIView):
    """Get or update user guardrail settings."""
    permission_classes = [IsAuthenticated]
    
    def get(self, request):
        settings_obj, created = GuardrailSettings.objects.get_or_create(user=request.user)
        serializer = GuardrailSettingsSerializer(settings_obj)
        return Response(serializer.data)
    
    def post(self, request):
        settings_obj, created = GuardrailSettings.objects.get_or_create(user=request.user)
        serializer = GuardrailSettingsSerializer(settings_obj, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class VoiceSampleView(APIView):
    """Voice sample upload endpoint."""
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]
    
    def post(self, request):
        serializer = VoiceSampleSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        audio_file = serializer.validated_data['audio_file']
        
        # Save audio file to media directory with sanitized filename
        # Use basename to prevent path traversal attacks (e.g., ../../../etc/passwd)
        safe_filename = os.path.basename(audio_file.name)
        user_dir = os.path.join(settings.MEDIA_ROOT, 'voice_samples', str(request.user.id))
        os.makedirs(user_dir, exist_ok=True)
        
        file_path = os.path.join(user_dir, safe_filename)
        with open(file_path, 'wb+') as destination:
            for chunk in audio_file.chunks():
                destination.write(chunk)
        
        # Update VoiceProfile
        voice_profile, created = VoiceProfile.objects.get_or_create(user=request.user)
        voice_profile.audio_sample_path = file_path
        voice_profile.save()
        
        # Enqueue Celery task for embedding extraction
        extract_voice_embedding.delay(request.user.id, file_path)
        
        return Response({
            'status': 'uploaded',
            'path': file_path
        }, status=status.HTTP_200_OK)
