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
from django.utils import timezone
from core.models import GlossaryTerm, GuardrailSettings, VoiceProfile
from calls.models import Call, GuardrailAction, MeetingNote, Transcription
from calls.services.guardrails import GuardrailProcessor
from calls.services.notes import MeetingNoteGenerator
from calls.services.notion import NotionSyncService
from calls.services.observability import collect_metrics
from calls.services.translation import TranslationService
from calls.services.tts import TTSService
from calls.tasks import extract_voice_embedding
from .serializers import (
    GlossaryTermSerializer,
    GuardrailSettingsSerializer,
    UserRegistrationSerializer,
    UserSerializer,
    VoiceSampleSerializer,
)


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

        # Create ElevenLabs Instant Voice Clone (129 languages) when API key is configured
        from calls.services.tts import clone_voice_elevenlabs

        cloned_voice_id = clone_voice_elevenlabs(
            name=f"tonal-user-{request.user.id}",
            audio_path=file_path,
        )
        if cloned_voice_id:
            voice_profile.elevenlabs_voice_id = cloned_voice_id
        voice_profile.save()

        # Enqueue Celery task for embedding extraction
        extract_voice_embedding.delay(request.user.id, file_path)

        return Response(
            {
                "status": "uploaded",
                "path": file_path,
                "voice_id": voice_profile.elevenlabs_voice_id,
            },
            status=status.HTTP_200_OK,
        )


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


class CallDetailView(APIView):
    """Retrieve metadata for a call owned by the authenticated user."""

    permission_classes = [IsAuthenticated]

    def get(self, request, call_id):
        call = get_object_or_404(Call, id=call_id, user=request.user)
        return Response(
            {
                "id": str(call.id),
                "start_time": call.start_time.isoformat(),
                "end_time": call.end_time.isoformat() if call.end_time else None,
                "source_language": call.source_language,
                "target_language": call.target_language,
                "status": call.status,
            }
        )


class CallStopView(APIView):
    """End a call session and generate a pending MeetingNote draft."""

    permission_classes = [IsAuthenticated]

    def post(self, request, call_id):
        call = get_object_or_404(Call, id=call_id, user=request.user)
        if call.status != "ended":
            call.status = "ended"
            call.end_time = timezone.now()
            call.save(update_fields=["status", "end_time"])

        note = MeetingNoteGenerator(call=call).generate_and_save()
        return Response(
            {
                "call_id": str(call.id),
                "status": call.status,
                "note_id": note.id,
                "approval_status": note.approval_status,
            },
            status=status.HTTP_200_OK,
        )


class CallTranscriptView(APIView):
    """Retrieve full transcript for a call owned by the authenticated user."""

    permission_classes = [IsAuthenticated]

    def get(self, request, call_id):
        call = get_object_or_404(Call, id=call_id, user=request.user)
        turns = Transcription.objects.filter(call=call).order_by("timestamp")
        return Response(
            {
                "call_id": str(call.id),
                "transcript": [
                    {
                        "id": t.id,
                        "timestamp": t.timestamp.isoformat(),
                        "original_text": t.original_text,
                        "translated_text": t.translated_text,
                        "source_language": t.source_language,
                        "target_language": t.target_language,
                        "confidence": t.confidence,
                        "is_final": t.is_final,
                    }
                    for t in turns
                ],
            }
        )


class CallNotesView(APIView):
    """Get, edit, or approve the structured MeetingNote draft for a call."""

    permission_classes = [IsAuthenticated]

    def get(self, request, call_id):
        call = get_object_or_404(Call, id=call_id, user=request.user)
        generator = MeetingNoteGenerator(call=call)
        note = MeetingNote.objects.filter(call=call).first()
        if note is None:
            note = generator.generate_and_save()
        return Response(
            {
                "id": note.id,
                "call_id": str(call.id),
                "transcript_json": note.transcript_json,
                "decisions": note.decisions,
                "follow_ups": note.follow_ups,
                "audit_trail": generator.build_masked_audit_trail(),
                "approval_status": note.approval_status,
                "notion_page_id": note.notion_page_id,
            }
        )

    def post(self, request, call_id):
        call = get_object_or_404(Call, id=call_id, user=request.user)
        note, _ = MeetingNote.objects.get_or_create(
            call=call,
            defaults={"transcript_json": MeetingNoteGenerator(call=call).generate()["transcript"]},
        )

        if "decisions" in request.data:
            note.decisions = request.data["decisions"]
        if "follow_ups" in request.data:
            note.follow_ups = request.data["follow_ups"]
        if "approval_status" in request.data:
            new_status = request.data["approval_status"]
            if new_status not in ("pending", "approved", "rejected"):
                return Response({"error": "Invalid approval_status"}, status=status.HTTP_400_BAD_REQUEST)
            note.approval_status = new_status
        note.save()

        return Response(
            {
                "id": note.id,
                "call_id": str(call.id),
                "decisions": note.decisions,
                "follow_ups": note.follow_ups,
                "approval_status": note.approval_status,
                "notion_page_id": note.notion_page_id,
            }
        )


class CallSyncNotionView(APIView):
    """Sync an approved MeetingNote to Notion with PII masking."""

    permission_classes = [IsAuthenticated]

    def post(self, request, call_id):
        call = get_object_or_404(Call, id=call_id, user=request.user)
        note = get_object_or_404(MeetingNote, call=call)
        if note.approval_status != "approved":
            return Response(
                {"error": "MeetingNote must be approved before syncing to Notion"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            result = NotionSyncService().sync_note(note)
        except Exception as exc:
            return Response({"error": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)

        return Response({"call_id": str(call.id), **result}, status=status.HTTP_200_OK)


class MetricsView(APIView):
    """Return observability and unit-economics metrics for the authenticated user."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(collect_metrics(request.user), status=status.HTTP_200_OK)


class GlossaryView(APIView):
    """List or create custom dictionary / pronunciation memory terms for the authenticated user."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        terms = GlossaryTerm.objects.filter(user=request.user).order_by("source_term")
        return Response(GlossaryTermSerializer(terms, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        source = str(request.data.get("source_term", "")).strip()
        existing = GlossaryTerm.objects.filter(user=request.user, source_term=source).first() if source else None
        serializer = (
            GlossaryTermSerializer(existing, data=request.data, partial=True)
            if existing
            else GlossaryTermSerializer(data=request.data)
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        term = serializer.save(user=request.user)
        code = status.HTTP_200_OK if existing else status.HTTP_201_CREATED
        return Response(GlossaryTermSerializer(term).data, status=code)


class GlossaryTermDetailView(APIView):
    """Update or delete a single custom glossary term owned by the authenticated user."""

    permission_classes = [IsAuthenticated]

    def patch(self, request, term_id):
        term = get_object_or_404(GlossaryTerm, id=term_id, user=request.user)
        serializer = GlossaryTermSerializer(term, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, term_id):
        term = get_object_or_404(GlossaryTerm, id=term_id, user=request.user)
        term.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
