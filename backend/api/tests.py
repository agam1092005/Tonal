"""Tests for authentication and API endpoints."""

from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework import status
from core.models import User, GuardrailSettings, VoiceProfile
from unittest.mock import patch
from io import BytesIO
from django.core.files.uploadedfile import SimpleUploadedFile


class AuthenticationTests(TestCase):
    """Test suite for authentication endpoints."""
    
    def setUp(self):
        self.client = APIClient()
        self.register_url = '/api/auth/register'
        self.login_url = '/api/auth/login'
        self.refresh_url = '/api/auth/refresh'
        self.me_url = '/api/users/me'
    
    def test_user_registration_success(self):
        """Test successful user registration."""
        data = {
            'email': 'test@example.com',
            'username': 'testuser',
            'password': 'testpass123'
        }
        response = self.client.post(self.register_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn('id', response.data)
        self.assertEqual(response.data['email'], 'test@example.com')
        
        # Verify user was created
        user = User.objects.get(email='test@example.com')
        self.assertIsNotNone(user)
        
        # Verify GuardrailSettings auto-created
        self.assertTrue(GuardrailSettings.objects.filter(user=user).exists())
        
        # Verify VoiceProfile auto-created
        self.assertTrue(VoiceProfile.objects.filter(user=user).exists())
    
    def test_user_registration_duplicate_email(self):
        """Test registration with duplicate email fails."""
        data = {
            'email': 'test@example.com',
            'username': 'testuser',
            'password': 'testpass123'
        }
        self.client.post(self.register_url, data, format='json')
        
        # Try to register again with same email
        data['username'] = 'testuser2'
        response = self.client.post(self.register_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
    
    def test_login_success(self):
        """Test successful login returns tokens."""
        # Create user
        User.objects.create_user(
            email='test@example.com',
            username='testuser',
            password='testpass123'
        )
        
        # Login
        data = {
            'email': 'test@example.com',
            'password': 'testpass123'
        }
        response = self.client.post(self.login_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('access', response.data)
        self.assertIn('refresh', response.data)
    
    def test_login_invalid_credentials(self):
        """Test login with invalid credentials fails."""
        data = {
            'email': 'nonexistent@example.com',
            'password': 'wrongpass'
        }
        response = self.client.post(self.login_url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
    
    def test_token_refresh(self):
        """Test token refresh endpoint."""
        # Create user and login
        User.objects.create_user(
            email='test@example.com',
            username='testuser',
            password='testpass123'
        )
        login_response = self.client.post(self.login_url, {
            'email': 'test@example.com',
            'password': 'testpass123'
        }, format='json')
        
        refresh_token = login_response.data['refresh']
        
        # Refresh token
        response = self.client.post(self.refresh_url, {
            'refresh': refresh_token
        }, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('access', response.data)
    
    def test_protected_endpoint_without_token(self):
        """Test accessing protected endpoint without token returns 401."""
        response = self.client.get(self.me_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
    
    def test_protected_endpoint_with_valid_token(self):
        """Test accessing protected endpoint with valid token returns 200."""
        # Create user and login
        User.objects.create_user(
            email='test@example.com',
            username='testuser',
            password='testpass123'
        )
        login_response = self.client.post(self.login_url, {
            'email': 'test@example.com',
            'password': 'testpass123'
        }, format='json')
        
        access_token = login_response.data['access']
        
        # Access protected endpoint
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {access_token}')
        response = self.client.get(self.me_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['email'], 'test@example.com')


class ProfileTests(TestCase):
    """Test suite for user profile endpoints."""
    
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            email='test@example.com',
            username='testuser',
            password='testpass123'
        )
        # Login to get token
        login_response = self.client.post('/api/auth/login', {
            'email': 'test@example.com',
            'password': 'testpass123'
        }, format='json')
        self.access_token = login_response.data['access']
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.access_token}')
    
    def test_get_user_profile(self):
        """Test retrieving current user profile."""
        response = self.client.get('/api/users/me')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['email'], 'test@example.com')
    
    def test_get_guardrail_settings(self):
        """Test retrieving guardrail settings (auto-created)."""
        response = self.client.get('/api/users/guardrails')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data['sensitive_data_enabled'])
        self.assertTrue(response.data['register_enabled'])
        self.assertTrue(response.data['profanity_enabled'])
        self.assertEqual(response.data['hold_timeout_seconds'], 30)
    
    def test_update_guardrail_settings(self):
        """Test updating guardrail settings."""
        data = {
            'profanity_enabled': False,
            'hold_timeout_seconds': 60
        }
        response = self.client.post('/api/users/guardrails', data, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.data['profanity_enabled'])
        self.assertEqual(response.data['hold_timeout_seconds'], 60)


class HealthCheckTest(TestCase):
    """Test suite for health check endpoint."""
    
    def test_health_check(self):
        """Test health check endpoint returns 200."""
        client = APIClient()
        response = client.get('/api/health/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['status'], 'ok')
        self.assertEqual(response.data['service'], 'tonal-backend')


class VoiceSampleTests(TestCase):
    """Test suite for voice sample upload."""
    
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            email='test@example.com',
            username='testuser',
            password='testpass123'
        )
        # Login to get token
        login_response = self.client.post('/api/auth/login', {
            'email': 'test@example.com',
            'password': 'testpass123'
        }, format='json')
        self.access_token = login_response.data['access']
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.access_token}')
    
    @patch('calls.tasks.extract_voice_embedding.delay')
    def test_voice_sample_upload(self, mock_celery_task):
        """Test voice sample upload saves file and enqueues Celery task."""
        # Create a fake audio file
        audio_content = b'fake audio data'
        audio_file = SimpleUploadedFile(
            name='voice_sample.wav',
            content=audio_content,
            content_type='audio/wav'
        )
        
        # Upload
        response = self.client.post(
            '/api/users/voice-sample',
            {'audio_file': audio_file},
            format='multipart'
        )
        
        # Assertions
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['status'], 'uploaded')
        self.assertIn('path', response.data)
        
        # Verify path contains sanitized filename (no directory traversal)
        self.assertIn('voice_sample.wav', response.data['path'])
        self.assertNotIn('..', response.data['path'])
        
        # Verify VoiceProfile was updated
        voice_profile = VoiceProfile.objects.get(user=self.user)
        self.assertIsNotNone(voice_profile.audio_sample_path)
        self.assertIn('voice_sample.wav', voice_profile.audio_sample_path)
        
        # Verify Celery task was called
        mock_celery_task.assert_called_once()
        call_args = mock_celery_task.call_args[0]
        self.assertEqual(call_args[0], self.user.id)
        self.assertIn('voice_sample.wav', call_args[1])
    
    @patch('calls.tasks.extract_voice_embedding.delay')
    def test_voice_sample_upload_sanitizes_filename(self, mock_celery_task):
        """Test voice sample upload sanitizes filenames to prevent path traversal."""
        # Create a file with malicious filename
        audio_content = b'fake audio data'
        audio_file = SimpleUploadedFile(
            name='../../etc/passwd',
            content=audio_content,
            content_type='audio/wav'
        )
        
        # Upload
        response = self.client.post(
            '/api/users/voice-sample',
            {'audio_file': audio_file},
            format='multipart'
        )
        
        # Assertions
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        
        # Verify path does not contain directory traversal
        self.assertNotIn('../../', response.data['path'])
        self.assertIn('passwd', response.data['path'])  # Only basename kept
        
        # Verify file is saved in user's directory
        self.assertIn(str(self.user.id), response.data['path'])
