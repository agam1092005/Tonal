"""API views for Tonal backend."""

import os
import redis
from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework_simplejwt.tokens import RefreshToken
from django.contrib.auth import authenticate
from django.conf import settings
from django.db import connection
from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404
from core.models import GuardrailSettings, VoiceProfile
from calls.models import Call, GuardrailAction
from calls.services.guardrails import GuardrailProcessor
from calls.services.translation import TranslationService
from calls.services.tts import TTSService
from calls.tasks import extract_voice_embedding
from .serializers import UserRegistrationSerializer, UserSerializer, GuardrailSettingsSerializer, VoiceSampleSerializer


class HealthCheckView(APIView):
    """Health check endpoint."""

    permission_classes = [AllowAny]

    def get(self, request):
        health_status = {"service": "tonal-backend"}
        overall_status = "ok"

        # Check database connection
        try:
            connection.ensure_connection()
            health_status["db"] = "connected"
        except Exception as e:
            health_status["db"] = f"error: {str(e)}"
            overall_status = "error"

        # Check Redis connection
        try:
            redis_client = redis.from_url(
                settings.REDIS_URL,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            redis_client.ping()
            health_status["redis"] = "connected"
        except Exception as e:
            health_status["redis"] = f"error: {str(e)}"
            overall_status = "error"

        health_status["status"] = overall_status
        return Response(
            health_status, status=status.HTTP_200_OK if overall_status == "ok" else status.HTTP_503_SERVICE_UNAVAILABLE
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
        email = request.data.get("email")
        password = request.data.get("password")

        if not email or not password:
            return Response({"error": "email and password required"}, status=status.HTTP_400_BAD_REQUEST)

        # Use Django's authenticate to properly handle auth signals and backends
        # Pass email as username since User.USERNAME_FIELD = 'email'
        user = authenticate(request=request, username=email, password=password)

        if user is not None:
            refresh = RefreshToken.for_user(user)
            return Response(
                {
                    "access": str(refresh.access_token),
                    "refresh": str(refresh),
                },
                status=status.HTTP_200_OK,
            )

        return Response({"error": "Invalid credentials"}, status=status.HTTP_401_UNAUTHORIZED)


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

        audio_file = serializer.validated_data["audio_file"]

        # Save audio file to media directory with sanitized filename
        # Use basename to prevent path traversal attacks (e.g., ../../../etc/passwd)
        safe_filename = os.path.basename(audio_file.name)
        user_dir = os.path.join(settings.MEDIA_ROOT, "voice_samples", str(request.user.id))
        os.makedirs(user_dir, exist_ok=True)

        file_path = os.path.join(user_dir, safe_filename)
        with open(file_path, "wb+") as destination:
            for chunk in audio_file.chunks():
                destination.write(chunk)

        # Update VoiceProfile
        voice_profile, created = VoiceProfile.objects.get_or_create(user=request.user)
        voice_profile.audio_sample_path = file_path
        voice_profile.save()

        # Enqueue Celery task for embedding extraction
        extract_voice_embedding.delay(request.user.id, file_path)

        return Response({"status": "uploaded", "path": file_path}, status=status.HTTP_200_OK)


class TranslationView(APIView):
    """Translate text between supported languages with caching and fallback."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        text = request.data.get("text")
        source_lang = request.data.get("source_lang", "en")
        target_lang = request.data.get("target_lang", "hi")

        if not text:
            return Response({"error": "text required"}, status=status.HTTP_400_BAD_REQUEST)

        service = TranslationService(source_lang=source_lang, target_lang=target_lang)
        result = service.translate_with_metadata(text)

        return Response(
            {
                "original": text,
                "translated": result["translated"],
                "source_lang": service.source_lang,
                "target_lang": service.target_lang,
                "provider": result["provider"],
                "cached": result["cached"],
                "latency_ms": result["latency_ms"],
            },
            status=status.HTTP_200_OK,
        )


class GuardrailCheckView(APIView):
    """Evaluate text against the authenticated user's guardrail settings."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        text = request.data.get("text")
        if text is None or text == "":
            return Response({"error": "text required"}, status=status.HTTP_400_BAD_REQUEST)

        call = None
        call_id = request.data.get("call_id")
        if call_id:
            call = get_object_or_404(Call, id=call_id, user=request.user)

        target_register = request.data.get("target_register", "formal")
        processor = GuardrailProcessor(user=request.user, call=call)
        result = processor.process(text, target_register=target_register)
        return Response(result, status=status.HTTP_200_OK)


class GuardrailApprovalView(APIView):
    """Approve a held guardrail action belonging to the authenticated user."""

    permission_classes = [IsAuthenticated]

    def post(self, request, action_id):
        action = get_object_or_404(GuardrailAction, id=action_id, call__user=request.user)
        action.user_approved = True
        action.save(update_fields=["user_approved"])
        return Response(
            {"id": action.id, "status": "approved", "user_approved": True},
            status=status.HTTP_200_OK,
        )


class TTSView(APIView):
    """Synthesize speech and stream LINEAR16 PCM audio chunks."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        text = request.data.get("text")
        if not text:
            return Response({"error": "text required"}, status=status.HTTP_400_BAD_REQUEST)

        language = request.data.get("language", "en-US")
        user_id = request.user.id if request.data.get("use_user_voice") else None

        service = TTSService(language_code=language)
        try:
            audio_chunks = list(service.synthesize_streaming(text, user_id=user_id))
        except Exception as exc:
            return Response(
                {"error": f"TTS synthesis failed: {str(exc)}"},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        return StreamingHttpResponse(
            iter(audio_chunks),
            content_type="audio/linear16",
            headers={"Content-Disposition": 'attachment; filename="speech.wav"'},
        )
