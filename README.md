# Tonal AI

**Real-time, guardrail-protected cross-language communication for global client, sales, and support calls.**

Tonal AI is a production-grade voice translation platform built for high-stakes conversations where language barriers and unvetted translations carry real business risk. Deployed as a **native macOS menu bar application** (`TonalAI.app` using Swift, SwiftUI, ScreenCaptureKit, CoreAudio, and AVFoundation—no meeting bot or browser extension required) backed by a hardened, Dockerized cloud backend, Tonal AI translates speech in real time across any app on macOS (Google Meet, Zoom, Teams, Slack, Discord, YouTube) while preserving natural tone, intent, and organizational policy.

> **MVP Scope:** Native macOS Menu Bar App (`English ↔ Hindi`) with OS-level `ScreenCaptureKit` echo-free capture (`excludesCurrentProcessAudio = true`), Apple hardware voice-processing AEC on the outgoing mic, and explicit CoreAudio virtual-cable routing (`BlackHole 2ch`). Roadmap expands to Japanese/multi-language pairs and native Windows/Linux clients.

---

## Why Tonal AI

Generic live translators optimize for speed at the expense of accuracy, compliance, and tone. Tonal AI adds a **configurable, policy-driven AI guardrail engine with human-in-the-loop (HITL) controls** directly inside the streaming pipeline:

- **Sensitive Data Holds (Deterministic + HITL):** Detects phone numbers, emails, SSNs, credit cards, prices, and long numeric sequences before TTS output—pausing synthesis for human review and approval rather than leaking unverified data.
- **Register & Tone Control:** User-toggleable formal vs. informal phrasing (e.g., polite honorifics / Hindi `आप` / Japanese keigo vs. casual phrasing) tailored per call.
- **Profanity & Abuse Sanitization:** Multilingual lexicon detection (English + Hindi/Hinglish) with optional LLM rewrite hooks that neutralize hostile phrasing while preserving core intent.
- **Low-Confidence Holds (Planned):** Flags noisy or code-switched segments instead of speaking hallucinated output.
- **Approval-Gated Post-Call Workflows:** Generates structured JSON meeting notes (transcript, key decisions, follow-ups) with a **PII-masked guardrail audit trail**. Nothing leaves the platform automatically—users review and approve before one-click Notion sync (with optional Gmail follow-up drafts and future CRM/deal-intelligence automation).

---

## Architecture Overview

```
macOS Menu Bar App (Swift / SwiftUI — TonalAI.app)
  ├─ Incoming: ScreenCaptureKit (excludesCurrentProcessAudio) → 16kHz PCM16 binary WS
  └─ Outgoing: AVAudioEngine (hardware AEC) → 16kHz PCM16 binary WS → BlackHole 2ch
                                               │
                                    Nginx Reverse Proxy
                               (Blue-Green Zero-Downtime Switch)
                                   ┌───────────┴───────────┐
                             backend-blue            backend-green
                            (Uvicorn ASGI)          (Uvicorn ASGI)
                                   └───────────┬───────────┘
         ┌─────────────────────────────────────┼─────────────────────────────────────┐
         │                                     │                                     │
   Streaming Pipeline (Live)          Data & Messaging Layer              Async Jobs (Celery)
   • ASR (AWS Transcribe - Phase 3)   • PostgreSQL 14 (persistent store)  • Speaker embedding extraction
   • Translation (AWS + Redis cache   • Redis 7 (Channels, cache, broker) • Meeting note generation (Phase 4)
     + OPUS MT fallback)              • S3 / encrypted media storage      • Notion sync w/ PII masking (Phase 4)
   • Guardrails (Sensitive, Register,
     Multilingual Profanity)
   • TTS (Google Cloud Neural2,
     LINEAR16 streaming)
```

For full system diagrams, WebSocket protocol specs, and database schema, see [ARCHITECTURE.md](docs/ARCHITECTURE.md), [PLAN.md](docs/PLAN.md), and [TECH_STACK.md](docs/TECH_STACK.md).

---

## Delivery Status

| Phase | Scope | Status |
|---|---|---|
| **Phase 1 — Foundation** | Django 4.2 + ASGI/Uvicorn + Channels + Redis, PostgreSQL models & migrations, JWT auth, Docker Compose, GitHub Actions CI/CD, live `/api/health/` DB+Redis ping | Complete |
| **Phase 2 — Core Services** | Translation service (AWS Translate + Redis cache + OPUS MT fallback), Guardrail engine (sensitive holds, register, EN/HI profanity), Google Cloud TTS streaming, speaker embedding service + Celery task wiring, Blue-Green Docker deployment | Complete |
| **Phase 3 — Client & Real-Time** | Native macOS Menu Bar App (`macos/TonalBar`, ScreenCaptureKit, CoreAudio, direct binary PCM16 WebSocket), AWS Transcribe streaming ASR, end-to-end live pipeline (`ws/call/<call_id>/`) | Complete |
| **Phase 4 — Post-Call & Observability** | Session notes extraction, approval-gated UI, Notion sync w/ PII masking, stage-by-stage latency/cost/error telemetry (`/api/metrics/`, optional JSON logs) | Complete |
| **Phase 5 — Quality & Production** | 50+ case evaluation benchmark, integration/load testing, AWS production hardening | Next |

Track task-level progress in [TASKS.md](docs/TASKS.md).

---

## Engineering Standards

- **Latency- & Cost-Optimized Routing:** Fast deterministic regex/lexicon pre-checks, 30-day Redis translation caching, and selective model fallbacks instead of single bloated LLM prompts.
- **Resilience:** Retries with bounded timeouts, graceful fallbacks (`AWS Translate → OPUS MT → original text`, `LLM rewriter → lexicon censor`), and live dependency health checks (`/api/health/` returns `503` if PostgreSQL or Redis fails).
- **Security:** JWT authentication (15-min access / 7-day refresh), Django `authenticate()` hooks, sanitized file uploads (`os.path.basename()`), strict CORS parsing, non-committed secrets (`.env`), and PII masking prior to external sync.
- **Zero-Downtime Operations:** Blue-Green Docker deployment behind Nginx with health-check gating, one-off expand-and-contract migrations, and instant rollback.
- **CI/CD Quality Gates:** GitHub Actions runs `flake8`, `black --check`, Django migrations, unit/integration tests against PostgreSQL 14 & Redis 7, and conditional Docker Hub image publishing on `main` (Node.js 24 actions).
- **Slim Core Images:** Heavy ML dependencies (`torch`, `transformers`, `librosa`) are isolated in `backend/requirements-ml.txt` so the core API container stays lightweight and fast to deploy.

---

## Quick Start (Local Development)

### Prerequisites
- Docker & Docker Compose
- Python 3.11+ (for running without Docker)
- PostgreSQL 14+ & Redis 7+ (included in Docker Compose)

### Option 1: Docker Compose

```bash
git clone https://github.com/agam1092005/Tonal.git
cd Tonal
cp .env.example .env
# Edit .env with your local values

docker compose up -d
docker compose exec backend python manage.py migrate
docker compose exec backend python manage.py createsuperuser  # optional
```

Services:
- API: `http://localhost:8000/api/`
- Health check: `http://localhost:8000/api/health/`
- Admin: `http://localhost:8000/admin/`

### Option 2: Local Python Environment

```bash
python3.11 -m venv backend/.venv
source backend/.venv/bin/activate
pip install -r backend/requirements.txt
# Optional for local speaker embeddings / OPUS MT fallback:
# pip install -r backend/requirements-ml.txt

cd backend
python manage.py migrate
uvicorn config.asgi:application --host 0.0.0.0 --port 8000 --reload
```

In a second terminal (optional, for async voice embedding tasks):

```bash
cd backend
celery -A config worker -l info
```

### Build & Run the Native macOS Menu Bar App

```bash
# Optional: install BlackHole 2ch for two-way outgoing voice injection into Meet/Zoom/Teams
brew install --cask blackhole-2ch

# Build TonalAI.app
./macos/build-app.sh
open macos/TonalAI.app
```

On first launch, grant **Screen & System Audio Recording** and **Microphone** permissions in macOS System Settings.

---

## Production Deployment (Blue-Green Docker)

Production runs two isolated backend slots (`backend-blue` and `backend-green`) behind Nginx (`docker-compose.prod.yml`) for zero-downtime releases and instant rollback:

```bash
# Initial startup (active slot: blue)
docker compose -f docker-compose.prod.yml up -d db redis worker backend-blue nginx

# Zero-downtime release to the idle slot
./deploy/scripts/blue-green-deploy.sh

# Instant rollback to the previous slot
./deploy/scripts/blue-green-deploy.sh --rollback
```

How cutover works:
1. Identifies the active slot (`blue` or `green`) from `deploy/nginx/active-upstream.conf`.
2. Builds/pulls the new release image for the **idle** slot.
3. Runs backward-compatible migrations once (`python manage.py migrate --noinput`).
4. Starts the idle slot and gates cutover on `GET /api/health/` (live PostgreSQL + Redis ping).
5. Swaps `active-upstream.conf`, validates with `nginx -t`, and runs `nginx -s reload`.
6. Refreshes the Celery worker and stops the previous slot (retained for fast rollback).

---

## API Reference

All endpoints except `/api/health/`, `/api/auth/register`, `/api/auth/login`, and `/api/auth/refresh` require `Authorization: Bearer <access_token>`.

### System
| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health/` | Live dependency check (`db` + Redis `ping`); returns `200` when healthy or `503` when degraded |

### Authentication & Profile
| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/auth/register` | Register a new user (`email`, `username`, `password`); auto-provisions `VoiceProfile` and `GuardrailSettings` via Django signals |
| `POST` | `/api/auth/login` | Authenticate and receive JWT `access` + `refresh` tokens |
| `POST` | `/api/auth/refresh` | Exchange a valid `refresh` token for a new `access` token |
| `GET` | `/api/users/me` | Retrieve current user profile |
| `GET` / `POST` | `/api/users/guardrails` | Read or update per-user guardrail toggles (`sensitive_data_enabled`, `register_enabled`, `profanity_enabled`, `hold_timeout_seconds`) |
| `POST` | `/api/users/voice-sample` | Upload a voice sample (`multipart/form-data`, sanitized filename) and enqueue async speaker embedding extraction |

### Real-Time Pipeline Services (Phase 2)
| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/translate` | Translate text (`text`, `source_lang`, `target_lang`); returns translation, `provider` (`cache`, `aws_translate`, `opus_mt`, `passthrough`), `cached`, and `latency_ms` |
| `POST` | `/api/guardrails/check` | Evaluate text against the user's guardrail settings (`text`, optional `call_id`, optional `target_register`); logs `GuardrailAction` audit records when `call_id` is provided |
| `POST` | `/api/guardrails/approve/<action_id>` | Human-in-the-loop approval for a held `GuardrailAction` owned by the authenticated user |
| `POST` | `/api/tts` | Synthesize speech (`text`, `language` in `en-US`/`en-IN`/`hi-IN`, optional `use_user_voice`) and stream `audio/linear16` (16kHz PCM) chunks |

### Post-Call Notes, Notion Sync & Metrics (Phase 4)
| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/calls/<call_id>/` | Retrieve call metadata |
| `POST` | `/api/calls/<call_id>/stop` | End call and generate a pending PII-masked `MeetingNote` draft |
| `GET` | `/api/calls/<call_id>/transcript` | Retrieve full transcript for the call |
| `GET` / `POST` | `/api/calls/<call_id>/notes` | Fetch draft + masked audit trail, or edit/approve/reject the note |
| `POST` | `/api/calls/<call_id>/sync-notion` | Sync an **approved** meeting note to Notion with PII masking (`400` if unapproved) |
| `GET` | `/api/metrics/` | Aggregated call, guardrail, note, and unit-economics metrics for the user |

### Admin Console & RBAC API
| Method | Endpoint | Permission | Description |
|---|---|---|---|
| `GET` | `/api/admin/overview/` | `view_dashboard` | System KPIs, active/completed calls, pending HITL holds, DB status, active deployment slot |
| `GET` | `/api/admin/users/` | `manage_users` | User directory with RBAC roles, voice profile status, and call counts |
| `PATCH` | `/api/admin/users/<user_id>/role/` | `manage_roles` | Assign RBAC role (`owner`, `admin`, `reviewer`, `operator`, `viewer`) or toggle active status |
| `GET` | `/api/admin/rbac/matrix/` | `view_dashboard` | Canonical 12-permission × 5-role access matrix |
| `GET` | `/api/admin/audit-logs/` | `view_audit_logs` | Filterable PII-masked guardrail audit trail |
| `GET` | `/api/admin/calls/` | `view_calls` | Organization-wide call sessions list |
| `POST` | `/api/admin/guardrails/approve/<action_id>/` | `approve_holds` | Approve or block held segments from the admin console |

---

## Testing & Code Quality

```bash
cd backend

# System & migration checks
python manage.py check
python manage.py makemigrations --check --dry-run

# Run test suite (39 tests covering Phases 1–4 + Admin RBAC)
DATABASE_URL="" MEDIA_ROOT=/tmp/tonal_media python manage.py test --verbosity=2

# Lint & formatting (matches CI)
flake8 core api calls config manage.py
black --check --exclude migrations core api calls config manage.py
```

---

## Repository Structure

```
Tonal/
├── admin-dashboard/           # Minimal Production Admin Console (React + TS + Vite)
│   └── src/                   # Overview, Calls, Guardrails/HITL, Users & RBAC Matrix, Blue-Green Ops
├── macos/                     # Native macOS Menu Bar App (Swift, SwiftUI, ScreenCaptureKit, CoreAudio)
│   ├── Package.swift          # SwiftPM package definition
│   ├── Info.plist             # LSUIElement menu bar app config & permission descriptions
│   ├── build-app.sh           # Builds & ad-hoc signs TonalAI.app
│   └── Sources/TonalBar/      # AppController, SystemAudioCapture, MicAudioCapture, PCMPlayer, WebSocket, MenuBarView
├── backend/
│   ├── config/                # Django settings, ASGI/WSGI, Channels routing, Celery config
│   ├── core/                  # Custom User, VoiceProfile, GuardrailSettings, post_save signals
│   ├── calls/                 # Call, Transcription, GuardrailAction, MeetingNote models & tasks
│   │   ├── services/          # Translation, Guardrail Engine, TTS, Speaker Embedding services
│   │   └── tests.py           # Phase 2 service & endpoint tests
│   ├── api/                   # DRF views, serializers, URL routing, Phase 1 tests
│   ├── requirements.txt       # Slim runtime dependencies
│   ├── requirements-ml.txt    # Optional ML dependencies (torch, transformers, librosa)
│   ├── .flake8                # Flake8 config (Black-compatible)
│   └── pyproject.toml         # Black formatting config
├── deploy/
│   ├── nginx/                 # Nginx reverse proxy & blue/green upstream configs
│   └── scripts/               # Automated Blue-Green deploy & rollback script
├── docs/                      # Architecture, roadmap, stack specs & task tracker
│   ├── ARCHITECTURE.md        # System architecture, schema, WebSocket protocol, Blue-Green design
│   ├── PLAN.md                # Product plan, decisions, risk matrix, roadmap
│   ├── TECH_STACK.md          # Frontend, backend, infra, and external service specs
│   └── TASKS.md               # Detailed 16-task implementation tracker
├── .github/workflows/ci.yml   # GitHub Actions CI/CD pipeline (Node.js 24 actions)
├── Dockerfile                 # Multi-stage production backend image
├── docker-compose.yml         # Local development stack
└── docker-compose.prod.yml    # Production Blue-Green deployment stack
```

---

## Environment Variables

Copy `.env.example` to `.env` and configure:

- **Core (required):** `SECRET_KEY`, `DATABASE_URL`, `REDIS_URL`
- **Security:** `DEBUG` (`False` in production), `ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`
- **Docker Compose DB helpers:** `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`
- **External APIs:** `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`, `GOOGLE_CLOUD_TTS_API_KEY`, `NOTION_API_TOKEN`
- **CI Docker Hub Publishing (GitHub Secrets):** `DOCKER_USERNAME`, `DOCKER_PASSWORD`

Never commit `.env` files, API keys, or service credentials.

---

## License

Proprietary — © Tonal AI. All rights reserved.
