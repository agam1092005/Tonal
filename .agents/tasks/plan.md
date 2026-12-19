# Implementation Plan: Tonal MVP Phase 1 (Tasks 1-3)

This plan covers the foundation layer of the Tonal backend: Django setup with ASGI/WebSocket support, Docker containerization with CI/CD, and JWT authentication with profile management.

---

## Task 1: Django Backend + ASGI + Redis Setup

### Core Models

Based on ARCHITECTURE.md and TASKS.md, the data model must support:
- User accounts with persistent storage (no Firebase, backend-managed)
- Voice profiles with speaker embeddings (512-dim vectors stored as JSONB)
- Call sessions with language pair and guardrail settings
- Transcriptions with original + translated text
- Guardrail audit trail (holds, sanitizations, rephrases)
- Meeting notes with approval workflow

### Implementation Steps

- [ ] 1. Initialize Django project structure with proper app separation.
      Create the Django project (`config`) and three apps: `core` (User, VoiceProfile, GuardrailSettings models), `api` (REST endpoints), and `calls` (Call, Transcription, GuardrailAction, MeetingNote models).
      Files: 
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/manage.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/config/__init__.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/config/settings.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/config/urls.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/config/asgi.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/config/wsgi.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/core/__init__.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/core/apps.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/core/models.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/core/admin.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/api/__init__.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/api/apps.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/api/views.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/api/serializers.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/api/urls.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/calls/__init__.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/calls/apps.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/calls/models.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/calls/tasks.py`
      Verify: Run `python backend/manage.py check` and confirm zero errors.

- [ ] 2. Create requirements.txt with exact versions from TECH_STACK.md.
      Install Django 4.2.8, djangorestframework 3.14.0, djangorestframework-simplejwt 5.3.0, django-cors-headers 4.3.1, channels 4.0.0, channels-redis 4.1.0, uvicorn[standard] 0.24.0, psycopg2-binary 2.9.9, python-dotenv 1.0.0, celery 5.3.4, redis 5.0.1.
      Files: `/Users/agam1092005/Desktop/Projects/Tonal/backend/requirements.txt`
      Verify: `pip install -r backend/requirements.txt` completes without errors in a Python 3.11 venv.

- [ ] 3. Configure settings.py for PostgreSQL, Redis, Django Channels, and CORS.
      Set `DATABASES` to use `dj-database-url` with `DATABASE_URL` env var. Configure `CHANNEL_LAYERS` with Redis backend at `REDIS_URL`. Add `channels`, `rest_framework`, `rest_framework_simplejwt`, `corsheaders` to `INSTALLED_APPS`. Set `CORS_ALLOWED_ORIGINS` from env var. Configure `DEBUG`, `SECRET_KEY`, `ALLOWED_HOSTS` from environment variables with defaults for local dev.
      Files: `/Users/agam1092005/Desktop/Projects/Tonal/backend/config/settings.py`
      Verify: `python backend/manage.py check` passes. Import `config.settings` in a Python shell and confirm `DATABASES`, `CHANNEL_LAYERS`, `INSTALLED_APPS` are correctly set.

- [ ] 4. Create core models: User (email, password, created_at, updated_at), VoiceProfile (user FK, embedding_vector JSONB, audio_sample_path, created_at, updated_at), GuardrailSettings (user FK, sensitive_data_enabled, register_enabled, profanity_enabled, hold_timeout_seconds INT default 30).
      Use Django's AbstractBaseUser for User model with custom UserManager. VoiceProfile has OneToOne relationship to User. GuardrailSettings has OneToOne to User with default values per ARCHITECTURE.md schema.
      Files: `/Users/agam1092005/Desktop/Projects/Tonal/backend/core/models.py`
      Verify: `python backend/manage.py makemigrations core` creates migration file. `python backend/manage.py migrate` applies it. Create a User in Django shell and confirm `User.objects.create_user(email='test@test.com', password='pass')` works.

- [ ] 5. Create calls models: Call (id UUID primary key, user FK, start_time, end_time nullable, source_language default 'en', target_language default 'hi', status default 'active'), Transcription (call FK, timestamp, original_text, translated_text, source_language, target_language, confidence float, is_final boolean), GuardrailAction (call FK, original_text, action_type choices ['hold', 'sanitize', 'rephrase'], reason, result_text, user_approved boolean default False, created_at), MeetingNote (call FK unique, transcript_json JSONB, decisions JSONB, follow_ups JSONB, approval_status default 'pending', notion_page_id nullable, created_at, updated_at).
      Add indexes: idx_call_user_start on Call(user_id, start_time DESC), idx_transcription_call on Transcription(call_id, timestamp), idx_guardrailaction_call on GuardrailAction(call_id, created_at DESC).
      Files: `/Users/agam1092005/Desktop/Projects/Tonal/backend/calls/models.py`
      Verify: `python backend/manage.py makemigrations calls && python backend/manage.py migrate` runs successfully. Create a Call object in Django shell and confirm relationships work.

- [ ] 6. Configure ASGI with Django Channels routing and create test WebSocket consumer.
      In `config/asgi.py`, set up ProtocolTypeRouter with http → Django ASGI app, websocket → AuthMiddlewareStack → URLRouter. Create `config/routing.py` with websocket urlpatterns. Create `config/consumers.py` with a TestConsumer that echoes messages back.
      Files: 
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/config/asgi.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/config/routing.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/config/consumers.py`
      Verify: `uvicorn config.asgi:application --host 0.0.0.0 --port 8000` starts without errors. Use wscat or browser WebSocket to connect to `ws://localhost:8000/ws/test/` and confirm echo response.

- [ ] 7. Create health check endpoint that tests database and Redis connectivity.
      In `api/views.py`, create `health_check` function-based view decorated with `@api_view(['GET'])` and `@permission_classes([AllowAny])`. Test PostgreSQL with `connection.ensure_connection()`, test Redis with `get_channel_layer().send('test', {'type': 'test.message'})` wrapped in try/except. Return JSON with status 'ok' or 'error' and individual service statuses. Add route in `api/urls.py`.
      Files: 
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/api/views.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/api/urls.py`
      Verify: `curl http://localhost:8000/api/health/` returns HTTP 200 with JSON `{"status": "ok", "db": "connected", "redis": "connected"}` when PostgreSQL and Redis are running.

- [ ] 8. Create .env.example template documenting all required environment variables.
      Include DEBUG, SECRET_KEY, ALLOWED_HOSTS, DATABASE_URL (postgresql://user:password@localhost:5432/tonal), REDIS_URL (redis://localhost:6379/0), AWS credentials (ACCESS_KEY_ID, SECRET_ACCESS_KEY, REGION), GOOGLE_CLOUD_TTS_API_KEY, NOTION_API_TOKEN, CORS_ALLOWED_ORIGINS. Add comments explaining each variable and example values.
      Files: `/Users/agam1092005/Desktop/Projects/Tonal/.env.example`
      Verify: Every setting in `config/settings.py` that reads from environment has a corresponding entry in .env.example. Create `.env` from template and confirm Django loads it with python-dotenv.

---

## Task 2: Docker & CI/CD Pipeline

### Docker Strategy

Multi-stage build to minimize image size: builder stage installs dependencies with build tools, runtime stage copies wheels and runs with minimal packages. Health check integrated at container level to monitor backend readiness.

### Implementation Steps

- [ ] 9. Create multi-stage Dockerfile with python:3.11-slim base.
      Stage 1 (builder): install build-essential and libpq-dev, copy requirements.txt, run `pip install --user --no-cache-dir -r requirements.txt`. Stage 2 (runtime): install only libpq5 (runtime PostgreSQL lib), copy /root/.local from builder, set PATH, copy application code to /app, expose port 8000, add HEALTHCHECK that curls /api/health/ every 30s. CMD runs `uvicorn config.asgi:application --host 0.0.0.0 --port 8000 --workers 4`.
      Files: `/Users/agam1092005/Desktop/Projects/Tonal/Dockerfile`
      Verify: `docker build -t tonal-backend .` completes successfully. `docker images` shows tonal-backend image under 500MB.

- [ ] 10. Create docker-compose.yml with backend, PostgreSQL 14, Redis 7, and Celery worker services.
      Define four services: `db` (postgres:14-alpine with POSTGRES_PASSWORD, POSTGRES_DB env vars, volume mount for data persistence, port 5432), `redis` (redis:7-alpine, port 6379), `backend` (build from Dockerfile, command uvicorn with --reload for dev, volume mount current dir to /app, env vars DATABASE_URL, REDIS_URL, DEBUG, SECRET_KEY, depends_on db and redis, port 8000), `celery` (build from Dockerfile, command `celery -A config worker -l info`, same env vars and dependencies as backend). Create named volume `postgres_data`.
      Files: `/Users/agam1092005/Desktop/Projects/Tonal/docker-compose.yml`
      Verify: `docker-compose up -d` starts all four services. `docker-compose ps` shows all services running (Up). `curl http://localhost:8000/api/health/` returns 200 OK.

- [ ] 11. Create .dockerignore to exclude unnecessary files from Docker context.
      Exclude: .git, .gitignore, .env, .env.*, __pycache__, *.pyc, *.egg-info, dist, build, .venv, venv, node_modules, .pytest_cache, .coverage, htmlcov, .DS_Store, *.md (documentation), .github (CI workflows).
      Files: `/Users/agam1092005/Desktop/Projects/Tonal/.dockerignore`
      Verify: `docker build -t test .` and inspect build output confirms excluded files are not sent to Docker daemon (check "Sending build context" size is small, under 10MB).

- [ ] 12. Create .gitignore for Python, Django, and environment files.
      Exclude: __pycache__/, *.py[cod], *$py.class, .env, .env.*, *.log, db.sqlite3, media/, staticfiles/, .venv/, venv/, .pytest_cache/, .coverage, htmlcov/, .DS_Store, .idea/, .vscode/, *.swp, node_modules/.
      Files: `/Users/agam1092005/Desktop/Projects/Tonal/.gitignore`
      Verify: `git status` after creating .env and Python cache files confirms they are ignored.

- [ ] 13. Create GitHub Actions workflow for testing, linting, building, and pushing Docker image.
      In `.github/workflows/ci.yml`, define two jobs: `test` (runs on ubuntu-latest with PostgreSQL and Redis services, installs Python 3.11, caches pip dependencies, runs migrations, runs `python manage.py test`, runs flake8 and black linting) and `build-push` (needs test, only on main branch, sets up Docker Buildx, logs into Docker Hub using secrets, builds and pushes image with tags `latest` and git SHA). Add secrets DOCKER_USERNAME and DOCKER_PASSWORD to repo.
      Files: `/Users/agam1092005/Desktop/Projects/Tonal/.github/workflows/ci.yml`
      Verify: Push to a test branch and confirm GitHub Actions triggers. Check workflow run shows test job executes migrations and tests. On push to main, confirm build-push job creates Docker image in Docker Hub (or skip Docker Hub push for local testing).

---

## Task 3: JWT Authentication & Profile Management API

### Authentication Flow

User registers with email/password → backend hashes password with PBKDF2 → returns success. User logs in → backend validates credentials → returns access token (15 min TTL) + refresh token (7 day TTL). Protected endpoints validate access token from Authorization: Bearer header. Refresh endpoint exchanges valid refresh token for new access token.

### Implementation Steps

- [ ] 14. Configure djangorestframework-simplejwt in settings.py.
      Add `rest_framework_simplejwt` to INSTALLED_APPS. Set REST_FRAMEWORK authentication classes to `['rest_framework_simplejwt.authentication.JWTAuthentication']` and default permission classes to `['rest_framework.permissions.IsAuthenticated']`. Configure SIMPLE_JWT with ACCESS_TOKEN_LIFETIME 15 minutes, REFRESH_TOKEN_LIFETIME 7 days, ALGORITHM HS256, SIGNING_KEY from SECRET_KEY.
      Files: `/Users/agam1092005/Desktop/Projects/Tonal/backend/config/settings.py`
      Verify: Import `rest_framework_simplejwt.tokens.RefreshToken` in Django shell and generate token for a user, confirm token validates and contains user_id.

- [ ] 15. Create User model with Django's AbstractBaseUser and custom UserManager.
      In `core/models.py`, create `CustomUserManager` with `create_user` and `create_superuser` methods that handle email (USERNAME_FIELD) and password hashing. Create `User` model extending AbstractBaseUser with fields: email (unique, indexed), password, is_active (default True), is_staff (default False), created_at, updated_at. Set USERNAME_FIELD = 'email', REQUIRED_FIELDS = [].
      Files: `/Users/agam1092005/Desktop/Projects/Tonal/backend/core/models.py`
      Verify: `python backend/manage.py makemigrations core && python backend/manage.py migrate` creates User table. `User.objects.create_user(email='test@example.com', password='testpass123')` creates user with hashed password.

- [ ] 16. Create serializers for user registration, user detail, and guardrail settings.
      In `api/serializers.py`, create `UserRegistrationSerializer` (ModelSerializer for User with password write_only, overrides create method to call User.objects.create_user), `UserSerializer` (ModelSerializer for User, read-only fields: id, email, created_at), `GuardrailSettingsSerializer` (ModelSerializer for GuardrailSettings with all boolean fields and hold_timeout_seconds).
      Files: `/Users/agam1092005/Desktop/Projects/Tonal/backend/api/serializers.py`
      Verify: Import serializers in Django shell, instantiate with test data, call `.is_valid()` and `.save()`, confirm User and GuardrailSettings objects are created in database.

- [ ] 17. Create authentication views: register, login (token obtain), refresh, user detail.
      In `api/views.py`, create `UserRegistrationView` (CreateAPIView with UserRegistrationSerializer, permission AllowAny), `UserDetailView` (RetrieveUpdateAPIView with UserSerializer, permission IsAuthenticated, get_object returns request.user). Import TokenObtainPairView and TokenRefreshView from rest_framework_simplejwt.views for login and refresh endpoints.
      Files: `/Users/agam1092005/Desktop/Projects/Tonal/backend/api/views.py`
      Verify: POST to `/api/auth/register` with `{"email": "user@test.com", "password": "pass123"}` returns 201. POST to `/api/auth/login` with same credentials returns access + refresh tokens. GET `/api/users/me` with `Authorization: Bearer <access_token>` returns user data.

- [ ] 18. Create guardrail settings view with auto-creation on first access.
      In `api/views.py`, create `GuardrailSettingsView` (RetrieveUpdateAPIView with GuardrailSettingsSerializer, permission IsAuthenticated, get_object uses `get_or_create(user=request.user)` to auto-create with defaults if not exists).
      Files: `/Users/agam1092005/Desktop/Projects/Tonal/backend/api/views.py`
      Verify: GET `/api/users/guardrails` with valid token returns default settings (all enabled, timeout 30s) and creates GuardrailSettings record. POST with `{"profanity_enabled": false}` updates setting and returns updated data.

- [ ] 19. Create voice sample upload endpoint and Celery task stub for embedding extraction.
      In `api/views.py`, create `VoiceSampleUploadView` (APIView with MultiPartParser, permission IsAuthenticated, saves uploaded audio file to media directory or S3, enqueues Celery task with user ID and file path, returns 202 Accepted with status 'processing'). In `calls/tasks.py`, create `@shared_task` function `extract_speaker_embedding(user_id, audio_path)` that logs "Processing voice sample for user {user_id}" (actual embedding extraction deferred to later task).
      Files: 
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/api/views.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/calls/tasks.py`
      Verify: POST to `/api/users/voice-sample` with multipart/form-data audio file returns 202. Check Celery worker logs confirm task `extract_speaker_embedding` executed with correct user_id.

- [ ] 20. Configure Celery with Redis broker and register tasks module.
      Create `config/celery.py` with Celery app configured to use REDIS_URL as broker and result backend. Set `task_serializer` to json, `result_serializer` to json, `accept_content` to ['json'], `timezone` to UTC. Add autodiscover_tasks for all INSTALLED_APPS. In `config/__init__.py`, import celery app to ensure it's loaded on Django start.
      Files: 
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/config/celery.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/config/__init__.py`
      Verify: Run `celery -A config worker -l info` from backend directory and confirm worker starts, discovers tasks from calls.tasks. Run Django shell, import task, call `.delay()` method, confirm task executes in worker terminal.

- [ ] 21. Wire all API endpoints into api/urls.py and include in main config/urls.py.
      In `api/urls.py`, create urlpatterns list with paths: `auth/register/` → UserRegistrationView, `auth/login/` → TokenObtainPairView, `auth/refresh/` → TokenRefreshView, `users/me/` → UserDetailView, `users/guardrails/` → GuardrailSettingsView, `users/voice-sample/` → VoiceSampleUploadView, `health/` → health_check. In `config/urls.py`, include `api.urls` at prefix `api/`.
      Files: 
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/api/urls.py`
        - `/Users/agam1092005/Desktop/Projects/Tonal/backend/config/urls.py`
      Verify: Run `python backend/manage.py show_urls` (or manually test) and confirm all endpoints are accessible at `/api/auth/*`, `/api/users/*`, `/api/health/`.

- [ ] 22. Write Django tests for authentication flow: registration, login, token refresh, protected endpoint access.
      Create `api/tests.py` with TestCase classes: `AuthenticationTests` (test_user_registration_success, test_user_registration_duplicate_email, test_login_success, test_login_invalid_credentials, test_token_refresh, test_protected_endpoint_without_token, test_protected_endpoint_with_valid_token), `ProfileTests` (test_get_user_profile, test_update_guardrail_settings). Use Django's APIClient for requests.
      Files: `/Users/agam1092005/Desktop/Projects/Tonal/backend/api/tests.py`
      Verify: Run `python backend/manage.py test api` and confirm all tests pass (at least 8 tests covering registration, login, refresh, profile access, guardrails).

---

## Verification Summary

After completing all 22 steps:

1. **Django project runs:** `python backend/manage.py runserver` starts without errors
2. **Uvicorn ASGI runs:** `uvicorn config.asgi:application --host 0.0.0.0 --port 8000` starts and handles HTTP + WebSocket
3. **Database connectivity:** `python backend/manage.py migrate` applies all migrations, models are queryable
4. **Redis connectivity:** Health check endpoint confirms Redis channel layer works
5. **WebSocket works:** Connect to `ws://localhost:8000/ws/test/` and receive echo response
6. **Docker builds:** `docker build -t tonal-backend .` succeeds, image size is reasonable
7. **Docker Compose works:** `docker-compose up -d` starts all services, health check passes
8. **CI pipeline runs:** GitHub Actions workflow executes tests and linting on push
9. **Authentication works:** Complete flow from registration → login → token → protected endpoint access
10. **Celery tasks work:** Upload voice sample triggers async task that executes in worker
11. **All tests pass:** `python backend/manage.py test` runs successfully with 100% pass rate

---

## Notes

- **Database:** PostgreSQL must be running (via Docker Compose or local install) before Django commands work
- **Redis:** Required for Django Channels and Celery; use Docker Compose service or local Redis
- **Environment variables:** Copy `.env.example` to `.env` and fill in real values for local dev
- **Migrations:** Run `python backend/manage.py makemigrations && python backend/manage.py migrate` after any model changes
- **Uvicorn workers:** Use `--workers 1` for development (auto-reload works), `--workers 4` for production
- **Celery worker:** Must be running separately for voice sample upload to complete (`celery -A config worker -l info`)
- **Health check:** Requires both PostgreSQL and Redis to be healthy; returns 500 if either fails
- **WebSocket auth:** Test consumer at `/ws/test/` has no auth; real call consumer (later task) will require JWT token
- **Model relationships:** VoiceProfile and GuardrailSettings have OneToOne to User; Call has ForeignKey to User; Transcription, GuardrailAction, MeetingNote have ForeignKey to Call
- **CORS:** Configure `CORS_ALLOWED_ORIGINS` in production to include Chrome extension ID and frontend domain
- **Secret key:** Generate with `python -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())'`
