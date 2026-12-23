"""Unit and API tests for Phase 2 services: Translation, Guardrails, TTS, and Speaker Embedding."""

from unittest.mock import MagicMock, patch

from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from calls.models import Call, GuardrailAction
from calls.services.guardrails import (
    GuardrailProcessor,
    ProfanityDetector,
    RegisterAdjuster,
    SensitiveDataDetector,
)
from calls.services.speaker_embedding import SpeakerEmbeddingService
from calls.services.translation import TranslationService
from calls.services.tts import TTSService
from core.models import GuardrailSettings, User


class TranslationServiceTests(TestCase):
    """Tests for AWS Translate wrapper, Redis cache, and OPUS MT fallback."""

    def test_cache_hit_skips_aws_call(self):
        mock_aws = MagicMock()
        mock_redis = MagicMock()
        mock_redis.get.return_value = "नमस्ते".encode("utf-8")

        service = TranslationService("en", "hi", translate_client=mock_aws, redis_client=mock_redis)
        result = service.translate_with_metadata("Hello")

        self.assertEqual(result["translated"], "नमस्ते")
        self.assertTrue(result["cached"])
        self.assertEqual(result["provider"], "cache")
        mock_aws.translate_text.assert_not_called()

    def test_aws_translate_success_and_caches(self):
        mock_aws = MagicMock()
        mock_aws.translate_text.return_value = {"TranslatedText": "आप कैसे हैं?"}
        mock_redis = MagicMock()
        mock_redis.get.return_value = None

        service = TranslationService("en", "hi", translate_client=mock_aws, redis_client=mock_redis)
        result = service.translate_with_metadata("How are you?")

        self.assertEqual(result["translated"], "आप कैसे हैं?")
        self.assertFalse(result["cached"])
        self.assertEqual(result["provider"], "aws_translate")
        mock_redis.setex.assert_called_once()

    def test_aws_failure_uses_opus_fallback(self):
        mock_aws = MagicMock()
        mock_aws.translate_text.side_effect = RuntimeError("quota exceeded")
        mock_redis = MagicMock()
        mock_redis.get.return_value = None

        service = TranslationService("en", "hi", translate_client=mock_aws, redis_client=mock_redis, max_retries=0)
        with patch.object(service, "_fallback_translate", return_value="फॉलबैक अनुवाद"):
            result = service.translate_with_metadata("Hello world")

        self.assertEqual(result["translated"], "फॉलबैक अनुवाद")
        self.assertEqual(result["provider"], "opus_mt")

    def test_passthrough_same_language(self):
        service = TranslationService("en", "en")
        result = service.translate_with_metadata("Same language")
        self.assertEqual(result["translated"], "Same language")
        self.assertEqual(result["provider"], "passthrough")


class GuardrailEngineTests(TestCase):
    """Tests for sensitive data holds, register adjuster, and multilingual profanity filter."""

    def test_sensitive_data_detector_and_mask(self):
        detector = SensitiveDataDetector()
        sample = "Email me at alice@example.com or call 9876543210, SSN 123-45-6789, price $99.50"
        matches = detector.detect(sample)
        names = {m[0] for m in matches}
        self.assertTrue({"email", "phone", "ssn", "price"}.issubset(names))

        masked = detector.mask(sample)
        self.assertIn("[EMAIL]", masked)
        self.assertIn("[PHONE]", masked)
        self.assertIn("[SSN]", masked)
        self.assertIn("[PRICE]", masked)

    def test_register_adjuster_formal(self):
        adjuster = RegisterAdjuster()
        updated, changed = adjuster.adjust_tone("hey thanks yaar", "formal")
        self.assertTrue(changed)
        self.assertIn("Hello", updated)
        self.assertIn("thank you", updated)
        self.assertIn("जी", updated)

    def test_profanity_detector_english_and_hindi(self):
        detector = ProfanityDetector()
        self.assertEqual(detector.detect("This is pure bullshit"), (True, "profanity"))
        self.assertEqual(detector.detect("यह बिल्कुल बकवास है"), (True, "profanity"))
        self.assertEqual(detector.detect("Good morning, let us begin"), (False, None))

        sanitized_hi = detector.sanitize("यह बिल्कुल बकवास है")
        self.assertNotIn("बकवास", sanitized_hi)
        self.assertIn("****", sanitized_hi)

    def test_guardrail_processor_records_actions_and_respects_toggles(self):
        user = User.objects.create_user(email="guard@example.com", username="guard", password="pw")
        call = Call.objects.create(user=user)
        processor = GuardrailProcessor(user=user, call=call)

        res = processor.process("hey my email is test@example.com")
        self.assertTrue(res["holds_active"])
        self.assertEqual(GuardrailAction.objects.filter(call=call).count(), 2)

        # Disable sensitive data & register toggles
        settings_obj = GuardrailSettings.objects.get(user=user)
        settings_obj.sensitive_data_enabled = False
        settings_obj.register_enabled = False
        settings_obj.save()

        processor_disabled = GuardrailProcessor(user=user, call=call)
        res2 = processor_disabled.process("hey my email is test@example.com")
        self.assertFalse(res2["holds_active"])
        self.assertEqual(res2["actions"], [])


class TTSAndEmbeddingServiceTests(TestCase):
    """Tests for Google Cloud TTS wrapper and SpeakerEmbeddingService."""

    def test_tts_synthesize_and_streaming(self):
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.audio_content = b"\x00" * 2500
        mock_client.synthesize_speech.return_value = mock_response

        service = TTSService(language_code="hi-IN", client=mock_client, chunk_size=1024)
        chunks = list(service.synthesize_streaming("नमस्ते", user_id=1))

        self.assertEqual(len(chunks), 3)
        self.assertEqual(b"".join(chunks), b"\x00" * 2500)
        mock_client.synthesize_speech.assert_called_once()

    def test_speaker_embedding_missing_file_raises(self):
        service = SpeakerEmbeddingService()
        with self.assertRaises(FileNotFoundError):
            service.extract_embedding("/tmp/does-not-exist-tonal.wav")


class Phase2APITests(TestCase):
    """Integration tests for Phase 2 REST endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(email="phase2@example.com", username="phase2", password="password123")
        login_res = self.client.post(
            "/api/auth/login",
            {"email": "phase2@example.com", "password": "password123"},
            format="json",
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login_res.data['access']}")

    @patch("api.views.TranslationService.translate_with_metadata")
    def test_translate_endpoint(self, mock_translate):
        mock_translate.return_value = {
            "translated": "नमस्ते",
            "provider": "aws_translate",
            "cached": False,
            "latency_ms": 12.5,
        }
        res = self.client.post(
            "/api/translate",
            {"text": "Hello", "source_lang": "en", "target_lang": "hi"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["translated"], "नमस्ते")
        self.assertEqual(res.data["provider"], "aws_translate")

    def test_guardrail_check_and_approve_flow(self):
        call = Call.objects.create(user=self.user)
        check_res = self.client.post(
            "/api/guardrails/check",
            {"text": "My phone is 9876543210", "call_id": str(call.id)},
            format="json",
        )
        self.assertEqual(check_res.status_code, status.HTTP_200_OK)
        self.assertTrue(check_res.data["holds_active"])
        action_id = check_res.data["actions"][0]["id"]

        approve_res = self.client.post(f"/api/guardrails/approve/{action_id}")
        self.assertEqual(approve_res.status_code, status.HTTP_200_OK)
        self.assertTrue(approve_res.data["user_approved"])
        self.assertTrue(GuardrailAction.objects.get(id=action_id).user_approved)

    @patch("api.views.TTSService.synthesize_streaming")
    def test_tts_endpoint_streams_audio(self, mock_stream):
        mock_stream.return_value = iter([b"chunk1", b"chunk2"])
        res = self.client.post(
            "/api/tts",
            {"text": "Hello", "language": "en-US"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res["Content-Type"], "audio/linear16")
        self.assertEqual(b"".join(res.streaming_content), b"chunk1chunk2")


class Phase3PipelineAndASRTests(TestCase):
    """Tests for Phase 3 ASR streaming service, RealTimePipeline, and WebSocket routing."""

    def test_asr_service_yields_normalized_transcripts(self):
        import asyncio
        from calls.services.asr import ASRService

        async def fake_audio():
            yield b"\x00\x01" * 160

        async def fake_event_stream():
            yield {
                "TranscriptEvent": {
                    "Transcript": {
                        "Results": [
                            {
                                "StartTime": 1.25,
                                "IsPartial": False,
                                "Alternatives": [{"Transcript": "Hello world", "Confidence": 0.94}],
                            }
                        ]
                    }
                }
            }

        service = ASRService(language_code="en", max_retries=1)

        async def run():
            with patch.object(service, "_start_stream_transcription", return_value=fake_event_stream()):
                return [item async for item in service.transcribe_stream(fake_audio(), call_id="c-1")]

        results = asyncio.run(run())
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["text"], "Hello world")
        self.assertTrue(results[0]["is_final"])
        self.assertAlmostEqual(results[0]["confidence"], 0.94)

    def test_asr_service_returns_retryable_error_on_failure(self):
        import asyncio
        from calls.services.asr import ASRService

        async def fake_audio():
            yield b"\x00" * 320

        service = ASRService(language_code="hi", max_retries=1)

        async def run():
            with patch.object(service, "_start_stream_transcription", side_effect=RuntimeError("boom")):
                return [item async for item in service.transcribe_stream(fake_audio(), call_id="c-2")]

        results = asyncio.run(run())
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["code"], "asr_failed")
        self.assertTrue(results[0]["retryable"])

    def test_realtime_pipeline_persists_transcript_and_triggers_hold(self):
        from calls.models import Transcription
        from calls.services.pipeline import RealTimePipeline

        user = User.objects.create_user(email="pipe@example.com", username="pipe", password="pw")
        call = Call.objects.create(user=user, source_language="en", target_language="hi")

        mock_trans = MagicMock()
        mock_trans.translate_with_metadata.return_value = {
            "translated": "मेरा ईमेल test@example.com है",
            "provider": "aws_translate",
            "cached": False,
            "latency_ms": 15.0,
        }
        mock_tts = MagicMock()
        mock_tts.synthesize.return_value = b"pcmbytes"

        pipeline = RealTimePipeline(
            user=user,
            call=call,
            translation_service=mock_trans,
            tts_service=mock_tts,
        )

        # Partial transcript should not hit DB or translation
        partial = pipeline.process_transcript({"text": "My em", "is_final": False, "timestamp": 0.5})
        self.assertFalse(partial["is_final"])
        mock_trans.translate_with_metadata.assert_not_called()

        # Final transcript with email should persist and flag hold
        final = pipeline.process_transcript(
            {"text": "My email is test@example.com", "is_final": True, "confidence": 0.91, "timestamp": 1.0}
        )
        self.assertTrue(final["is_final"])
        self.assertTrue(final["holds_active"])
        self.assertEqual(Transcription.objects.filter(call=call).count(), 1)

        # TTS payload encodes base64 PCM
        tts_msg = pipeline.synthesize_tts_payload("hello", timestamp=1.2)
        self.assertEqual(tts_msg["type"], "tts")
        self.assertTrue(tts_msg["isComplete"])

    def test_websocket_routing_includes_call_consumer(self):
        from config.routing import websocket_urlpatterns

        patterns = [str(p.pattern) for p in websocket_urlpatterns]
        self.assertTrue(any("ws/call/" in p for p in patterns))

    def test_extract_voice_embedding_task_updates_profile(self):
        from calls.tasks import extract_voice_embedding
        from core.models import VoiceProfile

        user = User.objects.create_user(email="task@example.com", username="taskuser", password="pw")
        with patch("calls.tasks.SpeakerEmbeddingService.extract_embedding", return_value=[0.1, 0.2, 0.3]):
            result = extract_voice_embedding.run(user.id, "/tmp/sample.wav")

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["embedding_dim"], 3)
        profile = VoiceProfile.objects.get(user=user)
        self.assertEqual(profile.audio_sample_path, "/tmp/sample.wav")
        self.assertEqual(profile.embedding_vector, [0.1, 0.2, 0.3])

    def test_extract_voice_embedding_task_skips_without_ml_deps(self):
        from calls.tasks import extract_voice_embedding

        user = User.objects.create_user(email="noml@example.com", username="noml", password="pw")
        with patch("calls.tasks.SpeakerEmbeddingService.extract_embedding", return_value=None):
            result = extract_voice_embedding.run(user.id, "/tmp/sample.wav")

        self.assertEqual(result["status"], "skipped_no_ml_deps")
        self.assertEqual(result["embedding_dim"], 0)

    def test_call_consumer_auth_and_end_call_lifecycle(self):
        import asyncio
        import json
        import uuid
        from unittest.mock import AsyncMock
        from rest_framework_simplejwt.tokens import RefreshToken
        from config.consumers import CallConsumer

        user = User.objects.create_user(email="ws@example.com", username="wsuser", password="pw")
        call_id = str(uuid.uuid4())
        call = Call.objects.create(id=call_id, user=user, source_language="en", target_language="hi", status="active")
        settings_obj = GuardrailSettings.objects.get(user=user)
        token = str(RefreshToken.for_user(user).access_token)

        consumer = CallConsumer()
        consumer.scope = {"url_route": {"kwargs": {"call_id": call_id}}}
        consumer.accept = AsyncMock()
        consumer.close = AsyncMock()
        sent = []

        async def capture_send(text_data=None, bytes_data=None):
            if text_data:
                sent.append(json.loads(text_data))

        consumer.send = capture_send

        async def idle_stream(*args, **kwargs):
            if False:
                yield {}

        async def sync_auth(tok):
            return user if tok == token else None

        async def sync_get_call(u, cid, src, tgt):
            return call

        async def sync_overrides(u, overrides):
            if "profanity" in overrides:
                settings_obj.profanity_enabled = bool(overrides["profanity"])
            return settings_obj.hold_timeout_seconds

        async def sync_end():
            call.status = "ended"
            return {"transcript_count": 0, "total_duration": 1}

        async def sync_build_pipeline(*args, **kwargs):
            return MagicMock()

        async def run():
            await consumer.connect()
            # Unauthenticated binary chunk rejected
            await consumer.receive(bytes_data=b"\x00\x01")
            self.assertEqual(sent[-1]["code"], "unauthorized")

            # Invalid JSON rejected
            await consumer.receive(text_data="{bad json")
            self.assertEqual(sent[-1]["code"], "invalid_json")

            with (
                patch.object(consumer, "_authenticate_jwt", side_effect=sync_auth),
                patch.object(consumer, "_get_or_create_call", side_effect=sync_get_call),
                patch.object(consumer, "_apply_guardrail_overrides", side_effect=sync_overrides),
                patch.object(consumer, "_build_pipeline", side_effect=sync_build_pipeline),
                patch.object(consumer, "_mark_call_ended", side_effect=sync_end),
                patch("calls.services.asr.ASRService.transcribe_stream", side_effect=idle_stream),
            ):
                # Invalid JWT closes connection
                await consumer.receive(text_data=json.dumps({"type": "auth", "token": "bad.jwt"}))
                self.assertEqual(sent[-1]["code"], "auth_failed")

                # Valid JWT initializes Call & emits ready
                await consumer.receive(
                    text_data=json.dumps(
                        {
                            "type": "auth",
                            "token": token,
                            "sourceLang": "en",
                            "targetLang": "hi",
                            "guardrails": {"profanity": False},
                        }
                    )
                )
                self.assertEqual(sent[-1]["type"], "ready")
                self.assertTrue(consumer.authenticated)
                self.assertEqual(str(consumer.call.id), call_id)

                await consumer.receive(text_data=json.dumps({"type": "end_call"}))
                self.assertEqual(sent[-1]["type"], "call_ended")
                self.assertEqual(sent[-1]["callId"], call_id)

        asyncio.run(run())
        self.assertEqual(call.status, "ended")
        self.assertFalse(settings_obj.profanity_enabled)

    def test_test_consumer_rejects_unauthenticated(self):
        import asyncio
        from unittest.mock import AsyncMock
        from django.contrib.auth.models import AnonymousUser
        from config.consumers import TestConsumer

        consumer = TestConsumer()
        consumer.scope = {"user": AnonymousUser()}
        consumer.accept = AsyncMock()
        consumer.close = AsyncMock()

        asyncio.run(consumer.connect())
        consumer.close.assert_awaited_once()
        consumer.accept.assert_not_awaited()


class Phase4PostCallTests(TestCase):
    """Tests for Phase 4 meeting notes, PII masking, Notion sync, and metrics."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(email="p4@example.com", username="p4user", password="password123")
        login_res = self.client.post(
            "/api/auth/login",
            {"email": "p4@example.com", "password": "password123"},
            format="json",
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login_res.data['access']}")

    def test_call_stop_notes_approval_and_notion_sync_flow(self):
        from calls.models import Transcription

        call = Call.objects.create(user=self.user, source_language="en", target_language="hi")
        Transcription.objects.create(
            call=call,
            original_text="We agreed on the plan. Send me details at bob@example.com",
            translated_text="हम योजना पर सहमत हुए।",
            source_language="en",
            target_language="hi",
            confidence=0.95,
            is_final=True,
        )
        GuardrailAction.objects.create(
            call=call,
            original_text="bob@example.com",
            action_type="hold",
            reason="sensitive_data",
            result_text="bob@example.com",
        )

        # Call detail & transcript
        detail_res = self.client.get(f"/api/calls/{call.id}/")
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK)
        transcript_res = self.client.get(f"/api/calls/{call.id}/transcript")
        self.assertEqual(len(transcript_res.data["transcript"]), 1)

        # Stop call generates pending MeetingNote
        stop_res = self.client.post(f"/api/calls/{call.id}/stop")
        self.assertEqual(stop_res.status_code, status.HTTP_200_OK)
        self.assertEqual(stop_res.data["approval_status"], "pending")

        # Get note verifies PII masking & extraction
        note_res = self.client.get(f"/api/calls/{call.id}/notes")
        self.assertEqual(note_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(note_res.data["decisions"]), 1)
        self.assertEqual(len(note_res.data["follow_ups"]), 1)
        self.assertIn("[EMAIL]", note_res.data["decisions"][0]["text"])
        self.assertIn("[EMAIL]", note_res.data["audit_trail"][0]["original_masked"])

        # Unapproved note cannot sync to Notion
        blocked_sync = self.client.post(f"/api/calls/{call.id}/sync-notion")
        self.assertEqual(blocked_sync.status_code, status.HTTP_400_BAD_REQUEST)

        # Approve note
        approve_res = self.client.post(
            f"/api/calls/{call.id}/notes",
            {"approval_status": "approved"},
            format="json",
        )
        self.assertEqual(approve_res.status_code, status.HTTP_200_OK)
        self.assertEqual(approve_res.data["approval_status"], "approved")

        # Approved note syncs to Notion
        with patch(
            "api.views.NotionSyncService.sync_note",
            return_value={"notion_page_id": "page-123", "status": "synced"},
        ):
            sync_res = self.client.post(f"/api/calls/{call.id}/sync-notion")
        self.assertEqual(sync_res.status_code, status.HTTP_200_OK)
        self.assertEqual(sync_res.data["notion_page_id"], "page-123")

        # Metrics endpoint reflects call, turn, hold, and approved note
        metrics_res = self.client.get("/api/metrics/")
        self.assertEqual(metrics_res.status_code, status.HTTP_200_OK)
        self.assertEqual(metrics_res.data["calls"]["completed"], 1)
        self.assertEqual(metrics_res.data["transcriptions"]["total_turns"], 1)
        self.assertEqual(metrics_res.data["guardrails"]["holds"], 1)
        self.assertEqual(metrics_res.data["notes"]["approved"], 1)

    def test_notion_sync_service_masks_pii_and_enforces_approval(self):
        from calls.models import MeetingNote
        from calls.services.notion import NotionSyncService

        call = Call.objects.create(user=self.user)
        note = MeetingNote.objects.create(
            call=call,
            transcript_json=[{"timestamp": "t1", "original": "Call 9876543210"}],
            decisions=[{"text": "Email alice@example.com"}],
            follow_ups=[],
            approval_status="pending",
        )
        mock_notion = MagicMock()
        mock_notion.pages.create.return_value = {"id": "notion-abc"}
        service = NotionSyncService(database_id="db-1", client=mock_notion)

        with self.assertRaises(PermissionError):
            service.sync_note(note)

        note.approval_status = "approved"
        note.save()
        res = service.sync_note(note)
        self.assertEqual(res["notion_page_id"], "notion-abc")

        sent_payload = str(mock_notion.pages.create.call_args.kwargs)
        self.assertNotIn("9876543210", sent_payload)
        self.assertNotIn("alice@example.com", sent_payload)
        self.assertIn("[PHONE]", sent_payload)
        self.assertIn("[EMAIL]", sent_payload)


class AdminRBACAndAPITests(TestCase):
    """Tests for RBAC permission matrix and /api/admin/* endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.owner = User.objects.create_user(email="owner@tonal.ai", username="owner1", password="pw", role="owner")
        self.operator = User.objects.create_user(email="op@tonal.ai", username="op1", password="pw", role="operator")
        self.viewer = User.objects.create_user(email="view@tonal.ai", username="view1", password="pw", role="viewer")

    def _auth(self, user):
        from rest_framework_simplejwt.tokens import RefreshToken

        token = str(RefreshToken.for_user(user).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_rbac_enforcement_on_admin_endpoints(self):
        # Operator cannot access admin overview or users
        self._auth(self.operator)
        self.assertEqual(self.client.get("/api/admin/overview/").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get("/api/admin/users/").status_code, status.HTTP_403_FORBIDDEN)

        # Viewer can view overview, calls, and audit logs, but cannot manage roles
        self._auth(self.viewer)
        self.assertEqual(self.client.get("/api/admin/overview/").status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get("/api/admin/calls/").status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get("/api/admin/audit-logs/").status_code, status.HTTP_200_OK)
        denied_res = self.client.patch(
            f"/api/admin/users/{self.operator.id}/role/",
            {"role": "admin"},
            format="json",
        )
        self.assertEqual(denied_res.status_code, status.HTTP_403_FORBIDDEN)

        # Owner can list users, view RBAC matrix, and promote operator -> reviewer
        self._auth(self.owner)
        matrix_res = self.client.get("/api/admin/rbac/matrix/")
        self.assertEqual(matrix_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(matrix_res.data["roles"]), 5)
        self.assertEqual(len(matrix_res.data["permissions"]), 12)

        users_res = self.client.get("/api/admin/users/")
        self.assertEqual(users_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(users_res.data["users"]), 3)

        patch_res = self.client.patch(
            f"/api/admin/users/{self.operator.id}/role/",
            {"role": "reviewer", "is_active": True},
            format="json",
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_res.data["role"], "reviewer")

        # Invalid role returns 400
        bad_role = self.client.patch(
            f"/api/admin/users/{self.operator.id}/role/",
            {"role": "wizard"},
            format="json",
        )
        self.assertEqual(bad_role.status_code, status.HTTP_400_BAD_REQUEST)

    def test_admin_guardrail_approval_endpoint(self):
        call = Call.objects.create(user=self.operator)
        action = GuardrailAction.objects.create(
            call=call,
            original_text="9876543210",
            action_type="hold",
            reason="sensitive_data",
            result_text="9876543210",
        )
        self._auth(self.owner)
        res = self.client.post(f"/api/admin/guardrails/approve/{action.id}/", {"approved": True}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(GuardrailAction.objects.get(id=action.id).user_approved)


class ConversationalPhysicsTests(TestCase):
    """Tests for code-switching, fillers, glossary memory, clause streaming, and prosody."""

    def test_strip_fillers_and_prosody_helpers(self):
        from calls.services.speech_utils import detect_prosody_style, estimate_speaking_speed, strip_fillers

        self.assertEqual(strip_fillers("um, uh, hello how are you?"), "hello how are you?")
        self.assertEqual(strip_fillers("हम्म, मैं ठीक हूँ"), "मैं ठीक हूँ")
        self.assertEqual(detect_prosody_style("Really?!"), 0.30)
        self.assertEqual(detect_prosody_style("Are you joining?"), 0.18)
        self.assertGreater(estimate_speaking_speed("one two three four five six seven eight", 1.5), 1.05)
        self.assertLess(estimate_speaking_speed("hello there my friend", 3.5), 1.0)

    def test_code_switching_passthrough_and_glossary_protection(self):
        from calls.services.speech_utils import protect_terms, restore_terms, should_passthrough_language
        from core.models import GlossaryTerm

        self.assertTrue(should_passthrough_language("See you at 3 PM IST", "hi", "en"))
        self.assertFalse(should_passthrough_language("कल मिलते हैं", "hi", "en"))
        self.assertTrue(should_passthrough_language("कल मिलते हैं", "en", "hi"))

        term = GlossaryTerm(source_term="Tonal AI", target_term="Tonal AI", pronunciation_hint="Toe-nal A I")
        protected, mappings = protect_terms("Welcome to Tonal AI at 3 PM IST", [term])
        self.assertNotIn("Tonal AI", protected)
        self.assertEqual(restore_terms(protected, mappings, for_tts=False), "Welcome to Tonal AI at 3 PM IST")
        self.assertEqual(restore_terms(protected, mappings, for_tts=True), "Welcome to Toe-nal A I at 3 PM IST")

    def test_clause_streaming_and_unspoken_tail(self):
        from calls.services.speech_utils import compute_unspoken_tail, extract_ready_clause

        clause = extract_ready_clause("Hello everyone, thanks for joining", "")
        self.assertEqual(clause, "Hello everyone,")
        self.assertIsNone(extract_ready_clause("Hello everyone, thanks", "Hello everyone,"))
        tail = compute_unspoken_tail("Hello everyone, thanks for joining today.", "Hello everyone,")
        self.assertEqual(tail, "thanks for joining today.")

    def test_glossary_api_crud_and_pipeline_integration(self):
        from calls.services.pipeline import RealTimePipeline
        from core.models import GlossaryTerm

        user = User.objects.create_user(email="dict@example.com", username="dict", password="pw")
        client = APIClient()
        client.force_authenticate(user=user)

        create = client.post(
            "/api/users/glossary",
            {"source_term": "Tonal", "target_term": "Tonal", "pronunciation_hint": "Toe-nal"},
            format="json",
        )
        self.assertEqual(create.status_code, status.HTTP_201_CREATED)
        term_id = create.data["id"]

        listed = client.get("/api/users/glossary")
        self.assertEqual(listed.status_code, status.HTTP_200_OK)
        self.assertEqual(len(listed.data), 1)

        mock_trans = MagicMock()
        mock_trans.translate_with_metadata.return_value = {
            "translated": "नमस्ते __TGL0__",
            "provider": "aws_translate",
            "cached": False,
            "latency_ms": 12.0,
        }
        mock_tts = MagicMock()
        call = Call.objects.create(user=user)
        pipeline = RealTimePipeline(
            user=user,
            call=call,
            source_lang="en",
            target_lang="hi",
            translation_service=mock_trans,
            tts_service=mock_tts,
        )
        stage = pipeline.process_transcript(
            {
                "result_id": "r1",
                "text": "Hello Tonal",
                "stable_text": "Hello Tonal,",
                "is_final": False,
                "timestamp": 0.0,
                "end_time": 1.0,
            }
        )
        self.assertTrue(stage["is_clause"])
        self.assertEqual(stage["translatedText"], "नमस्ते Tonal")
        self.assertEqual(stage["ttsText"], "नमस्ते Toe-nal")

        deleted = client.delete(f"/api/users/glossary/{term_id}")
        self.assertEqual(deleted.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(GlossaryTerm.objects.filter(user=user).count(), 0)
