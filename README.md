# Tonal MVP Backend

Production-grade real-time cross-language communication platform backend built with Django, ASGI, and WebSockets.

## Features

- **Real-time WebSocket Support**: Django Channels + Redis for bidirectional streaming
- **JWT Authentication**: Secure token-based authentication with refresh tokens
- **User Management**: Registration, login, profile management
- **Voice Profile Management**: Upload voice samples for speaker embedding extraction
- **Guardrail Settings**: User-toggleable settings for sensitive data, register, and profanity controls
- **Async Task Queue**: Celery for background processing
- **Production-Ready**: Docker, CI/CD, health checks, logging

## Prerequisites

- **Docker & Docker Compose** (recommended)
- **Python 3.11+** (for local development)
- **PostgreSQL 14+**
- **Redis 7+**

## Quick Start (Docker)

1. **Clone the repository**
   ```bash
   git clone <repo-url>
   cd Tonal
   ```

2. **Create environment file**
   ```bash
   cp .env.example .env
   # Edit .env with your configuration
   ```

3. **Start services**
   ```bash
   docker-compose up -d
   ```

4. **Run migrations**
   ```bash
   docker-compose exec backend python manage.py migrate
   ```

5. **Create superuser (optional)**
   ```bash
   docker-compose exec backend python manage.py createsuperuser
   ```

6. **Access the application**
   - Backend API: http://localhost:8000/api/
   - Health check: http://localhost:8000/api/health/
   - Admin panel: http://localhost:8000/admin/

## API Endpoints

### Authentication

**Register**
```bash
POST /api/auth/register
Content-Type: application/json

{
  "email": "user@example.com",
  "username": "username",
  "password": "password123"
}
```

**Login**
```bash
POST /api/auth/login
Content-Type: application/json

{
  "email": "user@example.com",
  "password": "password123"
}

Response:
{
  "access": "eyJ0eXAiOiJKV1QiLCJhbGc...",
  "refresh": "eyJ0eXAiOiJKV1QiLCJhbGc..."
}
```

**Refresh Token**
```bash
POST /api/auth/refresh
Content-Type: application/json

{
  "refresh": "eyJ0eXAiOiJKV1QiLCJhbGc..."
}

Response:
{
  "access": "eyJ0eXAiOiJKV1QiLCJhbGc..."
}
```

### User Profile

**Get Current User**
```bash
GET /api/users/me
Authorization: Bearer <access_token>

Response:
{
  "id": 1,
  "email": "user@example.com",
  "username": "username",
  "created_at": "2024-01-01T00:00:00Z"
}
```

**Get Guardrail Settings**
```bash
GET /api/users/guardrails
Authorization: Bearer <access_token>

Response:
{
  "sensitive_data_enabled": true,
  "register_enabled": true,
  "profanity_enabled": true,
  "hold_timeout_seconds": 30
}
```

**Update Guardrail Settings**
```bash
POST /api/users/guardrails
Authorization: Bearer <access_token>
Content-Type: application/json

{
  "profanity_enabled": false,
  "hold_timeout_seconds": 60
}
```

**Upload Voice Sample**
```bash
POST /api/users/voice-sample
Authorization: Bearer <access_token>
Content-Type: multipart/form-data

audio_file: <file>

Response:
{
  "status": "uploaded",
  "path": "/app/media/voice_samples/1/sample.wav"
}
```

### Health Check

```bash
GET /api/health/

Response:
{
  "status": "ok",
  "service": "tonal-backend"
}
```

## Local Development (Without Docker)

1. **Create virtual environment**
   ```bash
   python3.11 -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

2. **Install dependencies**
   ```bash
   cd backend
   pip install -r requirements.txt
   ```

3. **Set up PostgreSQL and Redis**
   ```bash
   # Install PostgreSQL and Redis locally, or use Docker:
   docker run -d -p 5432:5432 -e POSTGRES_PASSWORD=tonal_password -e POSTGRES_DB=tonal postgres:14
   docker run -d -p 6379:6379 redis:7
   ```

4. **Configure environment**
   ```bash
   cp .env.example .env
   # Edit .env with local database settings
   ```

5. **Run migrations**
   ```bash
   python manage.py migrate
   ```

6. **Create superuser**
   ```bash
   python manage.py createsuperuser
   ```

7. **Run development server**
   ```bash
   # Terminal 1: Django server
   uvicorn config.asgi:application --host 0.0.0.0 --port 8000 --reload
   
   # Terminal 2: Celery worker
   celery -A config worker -l info
   ```

## Running Tests

**All tests**
```bash
cd backend
python manage.py test
```

**With coverage**
```bash
coverage run --source='.' manage.py test
coverage report
```

**Specific test module**
```bash
python manage.py test api.tests.AuthenticationTests
```

## Project Structure

```
Tonal/
├── backend/
│   ├── config/            # Django settings and ASGI config
│   │   ├── __init__.py
│   │   ├── settings.py
│   │   ├── urls.py
│   │   ├── asgi.py
│   │   ├── wsgi.py
│   │   ├── celery.py
│   │   ├── routing.py     # WebSocket routing
│   │   └── consumers.py   # WebSocket consumers
│   ├── core/              # User and core models
│   │   ├── models.py      # User, VoiceProfile, GuardrailSettings
│   │   ├── admin.py
│   │   └── apps.py
│   ├── calls/             # Call session models
│   │   ├── models.py      # Call, Transcription, GuardrailAction, MeetingNote
│   │   ├── tasks.py       # Celery tasks
│   │   └── apps.py
│   ├── api/               # REST API endpoints
│   │   ├── views.py
│   │   ├── serializers.py
│   │   ├── urls.py
│   │   ├── tests.py
│   │   └── apps.py
│   ├── manage.py
│   └── requirements.txt
├── .github/
│   └── workflows/
│       └── ci.yml         # GitHub Actions CI/CD
├── Dockerfile
├── docker-compose.yml
├── .env.example
├── .gitignore
├── .dockerignore
└── README.md
```

## Technology Stack

- **Backend Framework**: Django 4.2 + Django REST Framework
- **ASGI Server**: Uvicorn
- **WebSocket**: Django Channels + Redis
- **Database**: PostgreSQL 14
- **Cache/Broker**: Redis 7
- **Task Queue**: Celery
- **Authentication**: JWT (djangorestframework-simplejwt)
- **Containerization**: Docker + Docker Compose
- **CI/CD**: GitHub Actions

## Environment Variables

See `.env.example` for all available environment variables.

**Required:**
- `SECRET_KEY`: Django secret key (generate with `python -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())'`)
- `DATABASE_URL`: PostgreSQL connection string
- `REDIS_URL`: Redis connection string

**Optional:**
- `DEBUG`: Enable debug mode (default: False)
- `ALLOWED_HOSTS`: Comma-separated list of allowed hosts
- `CORS_ALLOWED_ORIGINS`: Comma-separated list of allowed CORS origins

## CI/CD Pipeline

GitHub Actions workflow automatically:
1. Runs linting (flake8, black)
2. Runs migrations
3. Runs tests
4. Builds Docker image (on main branch)

## Production Deployment

1. **Set environment variables**
   - Set `DEBUG=False`
   - Use strong `SECRET_KEY`
   - Configure `ALLOWED_HOSTS`
   - Set `CORS_ALLOWED_ORIGINS`

2. **Run migrations**
   
   **Important**: For production, run migrations as a separate one-time job before starting application containers, not on every container start. The docker-compose.yml runs migrations automatically for local development convenience, but this pattern should be avoided in production.
   
   ```bash
   # Production: run once before deploy
   docker-compose run --rm backend python manage.py migrate
   
   # Or for Kubernetes/ECS: use an init container or one-time job
   ```

3. **Collect static files**
   ```bash
   docker-compose exec backend python manage.py collectstatic --no-input
   ```

4. **Set up SSL/TLS**
   - Use reverse proxy (nginx) with SSL certificate
   - Or use AWS ALB with ACM certificate

5. **Monitor health**
   - Health check endpoint: `/api/health/` (verifies live PostgreSQL and Redis ping; returns `503` if degraded)
   - Set up monitoring (CloudWatch, Datadog, etc.)

### Blue-Green Zero-Downtime Deployment (Docker)

Production uses two backend slots (`backend-blue` and `backend-green`) behind Nginx (`docker-compose.prod.yml`):

```bash
# First-time startup (starts on blue slot)
docker compose -f docker-compose.prod.yml up -d db redis worker backend-blue nginx

# Deploy a new release to the idle slot with health-check gating & zero-downtime switch
./deploy/scripts/blue-green-deploy.sh

# Instant rollback to the previous slot
./deploy/scripts/blue-green-deploy.sh --rollback
```

How it works:
1. Builds/pulls the new image for the idle slot (`blue` or `green`).
2. Runs `python manage.py migrate --noinput` as a one-off job before switching traffic.
3. Starts the idle slot and waits for `GET /api/health/` to succeed.
4. Swaps `deploy/nginx/active-upstream.conf`, validates with `nginx -t`, and reloads Nginx (`nginx -s reload`).
5. Refreshes the Celery worker and stops the previous slot (retained for fast rollback).

## Troubleshooting

**Docker containers won't start**
- Check logs: `docker-compose logs -f backend`
- Verify .env file exists and has correct values
- Ensure ports 8000, 5432, 6379 are not in use

**Database connection errors**
- Wait for PostgreSQL to be ready: `docker-compose exec db pg_isready`
- Verify DATABASE_URL in .env matches docker-compose.yml

**WebSocket connection fails**
- Ensure Redis is running: `docker-compose exec redis redis-cli ping`
- Check REDIS_URL in .env

**Tests failing**
- Run migrations: `python manage.py migrate`
- Check test database connection
- Verify all dependencies installed: `pip install -r requirements.txt`

## License

[Your License Here]

## Contributing

[Your Contributing Guidelines Here]
