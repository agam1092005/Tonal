# Tonal Tech Stack - Detailed Specifications

## Table of Contents
1. [Frontend Stack](#frontend-stack)
2. [Backend Stack](#backend-stack)
3. [Infrastructure & Deployment](#infrastructure--deployment)
4. [External Services](#external-services)
5. [Development Tools](#development-tools)
6. [Technology Decisions & Rationale](#technology-decisions--rationale)

---

## Frontend Stack

### Environment & Build
```
Node.js: 18.x LTS (or 20.x)
Package Manager: npm or yarn
Build Tool: Webpack 5 (Manifest V3 compatible)
Transpiler: TypeScript 5.x
```

### Core Framework
```
React: 18.x (UI rendering)
React Hooks: useState, useContext, useEffect (state management, lightweight)
TypeScript: 5.x (type safety)
```

### Chrome Extension APIs
```
Manifest V3 (latest Chrome extension standard)
chrome.tabCapture: Capture meeting audio
chrome.storage.local: Persist extension settings (guardrails, language pair)
chrome.webRequest: (Optional) intercept and monitor HTTP requests
chrome.runtime: Message passing between background/content scripts
```

### Audio & Media
```
Web Audio API: Local audio processing (resampling, chunking)
  - AudioContext for creating audio nodes
  - ScriptProcessorNode or AudioWorklet for real-time chunk processing
  - Resampling library: librosa-js or simple downsampling algorithm

Audio Playback:
  - HTMLAudioElement or Web Audio API's AudioContext.decodeAudioData()
  - For TTS preview playback (translated speech)
```

### WebSocket & HTTP
```
Dependency: ws (WebSocket client) or native WebSocket API
HTTP Client: axios or fetch API
Reconnection Logic: exponential backoff (3s, 6s, 12s, 30s max)
Request Timeout: 30s
```

### UI State Management
```
Approach: React Context API (lightweight, no Redux needed for MVP)
Stores:
  - UserContext: auth token, user profile, voice embedding status
  - CallContext: call ID, language pair, guardrail settings, call status
  - ExtensionState: WebSocket connection status, audio stream status
```

### UI Components
```
Popup UI:
  - Language pair selector (dropdown: English/Hindi)
  - Guardrail toggles (3 switches: sensitive data, register, profanity)
  - Call control buttons (Start, Stop, Pause)
  - Connection status indicator
  - Meeting note approval modal (post-call)

Options/Settings Page:
  - User profile display
  - Voice sample upload & playback
  - Guardrail rule customization
  - Debug logs viewer

Content Script:
  - Runs in Google Meet tab context
  - Communicates with background script
  - Monitors Meet call status
```

### Build Configuration
```
Webpack Config:
  - Entry: src/index.tsx (main popup), src/options.tsx, src/background.ts
  - Output: dist/popup.js, dist/options.js, dist/background.js
  - Plugins: CopyPlugin (copy manifest.json), DefinePlugin (env vars)
  - DevServer: webpack-dev-server for local testing

Manifest V3:
  - permissions: "tabCapture", "storage", "webRequest" (if needed)
  - host_permissions: ["https://*.google.com/*"]
  - content_scripts: [{matches: ["https://meet.google.com/*"], js: ["dist/content.js"]}]
  - background: {service_worker: "dist/background.js"}
  - action: {default_popup: "dist/popup.html", default_title: "Tonal"}
  - externally_connectable: {matches: ["https://*.google.com/*"]}
```

---

## Backend Stack

### Language & Runtime
```
Python: 3.11.x (latest stable)
Interpreter: CPython
Virtual Environment: venv or poetry
```

### Web Framework
```
Django: 4.2 LTS (long-term support)
  - Stability, battle-tested, excellent documentation
  - ORM for database abstraction
  - Admin panel for quick debugging

Django REST Framework (DRF): 3.14.x
  - REST API serialization, permissions, authentication
  - Viewsets for CRUD operations
  - Token/JWT authentication built-in

ASGI Server: Uvicorn 0.24.x
  - Async request handling (required for WebSocket support)
  - Single-threaded event loop (CPU-bound tasks offloaded to Celery)
  - Worker pool: 4–8 workers (scale with AWS CPU cores)

Django Channels: 4.0.x
  - WebSocket support in Django
  - Consumer API for handling WebSocket messages
  - Routing: URLRouter to map WebSocket paths to consumers
```

### Database & ORM
```
Database: PostgreSQL 14.x
  - JSONB columns for storing guardrail configs, speaker embeddings
  - Full-text search (future feature for call transcripts)
  - PostGIS extension (optional, for location-based features later)

ORM: Django ORM (built-in)
  - Models: User, Call, GuardrailSettings, MeetingNote, VoiceProfile, Transcription
  - Migrations: auto-generated, version-controlled in git

Connection Pooling: psycopg2-pool (included in psycopg2 2.9+)
  - Min connections: 5, Max connections: 20
```

### Caching & Message Broker
```
Cache Backend: Redis 7.x
  - Channel layer storage for Django Channels
  - Query result caching (optional)
  - Session storage (optional)

Message Broker: Redis (same instance for simplicity)
  - Celery broker for async task queue
  - Alternative: RabbitMQ if scaling to 100+ concurrent workers

Task Queue: Celery 5.3.x
  - Worker pool: prefork (multiprocessing)
  - Concurrency: 4 workers (scale with available CPU cores)
  - Tasks: voice embedding extraction, meeting note generation, Notion sync
  - Timeout: 5 minutes per task
```

### Authentication & Authorization
```
JWT (JSON Web Tokens):
  - Library: djangorestframework-simplejwt 5.3.x
  - Token Type: Bearer (HTTP Authorization header)
  - Payload: user_id, email, exp (expiration)
  - Access Token TTL: 15 minutes
  - Refresh Token TTL: 7 days
  - Algorithm: HS256 (HMAC SHA-256)
  - Secret Key: 256-bit random string (from environment)

Password Hashing:
  - Django's built-in PBKDF2 (password verification)
  - Alternative: bcrypt (if using django-cors-headers)

Permissions:
  - IsAuthenticated: User must be logged in
  - IsCallOwner: User can only view/edit their own calls
```

### API Structure
```
API Endpoints:
  POST   /api/auth/register               → Create user account
  POST   /api/auth/login                  → Get access + refresh tokens
  POST   /api/auth/refresh                → Renew access token
  GET    /api/users/me                    → Get current user profile
  POST   /api/users/voice-sample          → Upload voice sample, extract embedding
  GET    /api/users/guardrails            → Get user's guardrail settings
  POST   /api/users/guardrails            → Update guardrail settings
  
  WebSocket /ws/call/<call_id>/           → Real-time audio streaming + transcription
  
  GET    /api/calls/<call_id>/            → Get call metadata
  POST   /api/calls/<call_id>/stop        → End call
  GET    /api/calls/<call_id>/transcript  → Get full transcript (post-call)
  GET    /api/calls/<call_id>/notes       → Get meeting notes draft
  POST   /api/calls/<call_id>/notes       → Update/approve notes
  POST   /api/calls/<call_id>/sync-notion → Sync notes to Notion
  
  GET    /api/metrics/                    → Get system metrics (latency, cost, etc.)
  GET    /api/health/                     → Health check
```

### Real-Time Audio Pipeline (Synchronous)
```
Technology: async/await + asyncio (Python 3.11+)
  - DO NOT use Celery for live audio (adds broker overhead)
  - Reserve Celery strictly for post-call batch jobs

Flow:
  1. WebSocket receive audio chunk (16-bit PCM, 16kHz)
  2. Buffer into ASR service (AWS Transcribe streaming)
  3. On transcript update: immediately send to translation queue
  4. On translation result: apply guardrails (synchronously)
  5. If guardrail hold: emit to WebSocket, await user approval (timeout: 30s)
  6. On approval: send to TTS (Google Cloud TTS API)
  7. Stream TTS audio chunks back via WebSocket
  
Target Latency:
  - ASR latency: ~1s (AWS Transcribe Streaming)
  - Translation latency: ~0.3s (AWS Translate)
  - Guardrails processing: ~0.1s (lexicon + LLM rewrite)
  - TTS latency: ~0.5s (Google Cloud TTS)
  - Total: ~1.9s (acceptable for MVP)

Error Handling:
  - Timeout: 30s per stage, fail gracefully
  - Fallback: If translation fails, return original text
  - Circuit breaker: If TTS fails 3x, skip TTS and log warning
```

### Post-Call Async Tasks (Celery)
```
Task 1: Extract Speaker Embedding
  - Input: voice sample audio file
  - Process: Run Coqui speaker encoder on audio
  - Output: Store 512-dim embedding vector in DB
  - Timeout: 60s
  - Retry: 3 times with exponential backoff

Task 2: Generate Meeting Notes
  - Input: call transcript + guardrail audit log
  - Process: Heuristic extraction (regex for decisions, follow-ups)
  - Output: JSON structure (decisions, follow-ups, audit log)
  - Timeout: 120s
  - Retry: 1 time

Task 3: Sync to Notion
  - Input: approved meeting note JSON
  - Process: Create Notion database entry, apply PII masking
  - Output: Notion page link
  - Timeout: 30s
  - Retry: 3 times

Concurrency: 4 workers (scale with available cores)
```

### Logging & Observability
```
Logging Framework: Python logging module
  - Formatter: JSON (using python-json-logger)
  - Level: DEBUG (dev), INFO (prod)
  - Handlers: stdout (stdout for Docker logging), file (optional)
  
Instrumentation:
  - Log every request: method, path, status, latency
  - Log real-time pipeline stages: ASR time, translation time, TTS time
  - Log errors with full traceback
  - Log guardrail decisions: which rule triggered, hold reason

Metrics (Optional - Future):
  - Export to CloudWatch/Prometheus
  - Track: request latency (p50, p95, p99), error rate, DB connection pool usage
```

### Dependencies (requirements.txt)
```
Django==4.2.x
djangorestframework==3.14.x
djangorestframework-simplejwt==5.3.x
django-cors-headers==4.3.x
django-channels==4.0.x
channels-redis==4.1.x
uvicorn==0.24.x
gunicorn==21.x (for WSGI fallback, optional)

celery==5.3.x
redis==5.x

psycopg2-binary==2.9.x
python-dotenv==1.x

boto3==1.28.x (AWS Transcribe, Translate)
google-cloud-texttospeech==2.14.x
notion-client==2.2.x

transformers==4.35.x (HuggingFace, for Coqui speaker encoder fallback)
torch==2.1.x (PyTorch for ML models)
librosa==0.10.x (audio processing)
numpy==1.26.x
scipy==1.11.x

requests==2.31.x
python-json-logger==2.0.x
```

---

## Infrastructure & Deployment

### Containerization
```
Docker:
  - Base Image: python:3.11-slim (small footprint)
  - Multi-stage build:
    Stage 1 (builder): Install dependencies, compile wheels
    Stage 2 (runtime): Copy wheels, install system deps (libpq), run Uvicorn
  
  Dockerfile:
    FROM python:3.11-slim as builder
    RUN apt-get update && apt-get install -y build-essential libpq-dev
    COPY requirements.txt .
    RUN pip install --user --no-cache-dir -r requirements.txt
    
    FROM python:3.11-slim
    RUN apt-get update && apt-get install -y libpq5
    COPY --from=builder /root/.local /root/.local
    ENV PATH=/root/.local/bin:$PATH
    COPY . /app
    WORKDIR /app
    EXPOSE 8000
    CMD ["uvicorn", "config.asgi:application", "--host", "0.0.0.0", "--port", "8000", "--workers", "4"]

Compose File (docker-compose.yml):
  services:
    db:
      image: postgres:14-alpine
      environment: POSTGRES_PASSWORD=devpassword, POSTGRES_DB=tonal
    
    redis:
      image: redis:7-alpine
    
    backend:
      build: .
      ports: ["8000:8000"]
      depends_on: [db, redis]
      environment: DATABASE_URL, REDIS_URL
    
    celery:
      build: .
      command: celery -A config worker -l info
      depends_on: [db, redis]
      environment: DATABASE_URL, REDIS_URL

Health Check:
  - Endpoint: GET /api/health/
  - Response: {status: "ok", db: "connected", redis: "connected"} (live DB + Redis ping, 503 if degraded)
  - Interval: 30s

Blue-Green Production Deployment:
  - Compose File: docker-compose.prod.yml (backend-blue, backend-green, nginx, db, redis, worker)
  - Reverse Proxy: nginx:1.25-alpine with HTTP + WebSocket upgrade headers (`deploy/nginx/nginx.conf`)
  - Upstream Switch: `deploy/nginx/active-upstream.conf` swapped between `upstream-blue.conf` and `upstream-green.conf`
  - Automation Script: `deploy/scripts/blue-green-deploy.sh` (supports `--rollback`)
  - Zero-Downtime Gate: Health check on idle slot must pass before `nginx -s reload`
  - Migrations: One-off `migrate --noinput` job prior to cutover (expand-and-contract compatible)
```

### Hosting & Scaling

#### Option A: AWS Lightsail (Simplest)
```
Instance Type: lightsail.medium (2GB RAM, 1 vCPU)
  - Sufficient for MVP (5–10 concurrent calls)
  - Cost: ~$10/month

Setup:
  1. Create Lightsail instance (Ubuntu 22.04)
  2. Install Docker, docker-compose
  3. Clone repo, run docker-compose up -d
  4. Set up SSL with AWS Certificate Manager + load balancer

Scaling: Upgrade to lightsail.large if needed
```

#### Option B: AWS ECS + RDS (Scalable)
```
ECS Cluster:
  - Launch Type: EC2 (or Fargate if budget allows)
  - Task Definition: Backend (Uvicorn), Celery worker
  - Auto Scaling: Scale tasks to 2–10 based on CPU/memory

Load Balancer:
  - Application Load Balancer (ALB)
  - Target group: ECS tasks on port 8000
  - Health check: /api/health/ every 30s

RDS Database:
  - Instance Class: db.t3.micro (free tier, 12 months)
  - Storage: 20GB
  - Multi-AZ: disabled (MVP only)

Elasticache (Redis):
  - Instance Type: cache.t3.micro (free tier)
  - Engine: Redis 7.x
  - Multi-AZ: disabled (MVP only)

Estimated Cost: ~$50/month (after free tier expires)
```

#### Option C: AWS Lambda (Experimental)
```
Limitation: Lambda's 15-minute timeout is too short for long calls
Decision: NOT RECOMMENDED for MVP (use Lightsail or ECS instead)
Fallback: Use Lambda only for async tasks (Notion sync, embedding extraction)
```

### CI/CD Pipeline

#### GitHub Actions Workflow
```
Trigger: Push to main, PR to main

Steps:
  1. Checkout code
  2. Set up Python 3.11, Node.js 18
  3. Install backend dependencies
  4. Run Django migrations (test database)
  5. Run Django tests (./manage.py test)
  6. Run linting (flake8, black)
  7. Build Docker image
  8. Push to AWS ECR (or Docker Hub)
  9. Deploy to Lightsail/ECS (auto-deploy on main)

Secrets:
  - AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY
  - DOCKER_HUB_USERNAME, DOCKER_HUB_PASSWORD (optional)
  - DATABASE_URL (test database)

Workflow File: .github/workflows/ci.yml
```

---

## External Services

### Translation Service
```
Primary: AWS Translate
  - API: boto3 client (translate.translate_text)
  - Free Tier: 2M characters/month (12 months)
  - Pricing: $15 per 1M characters after free tier
  - Latency: ~300ms per request
  - Language Pair: en → hi (supported)
  - Quality: Good (neural model by default)

Fallback: Helsinki-NLP OPUS MT (en-hi)
  - Model: Helsinki-NLP/opus-mt-en-hi (HuggingFace)
  - Self-Hosted: Run on backend (requires 500MB memory, 1–2s latency)
  - Cost: Free (self-hosted)
  - Quality: Lower than AWS (~16 BLEU on Tatoeba test)
  - Trigger: Use if AWS quota exhausted or service fails

Caching:
  - Redis cache: Store translations by (source_text, language_pair) hash
  - TTL: 30 days
  - Expected hit rate: 20–30% (repeated phrases in calls)
```

### Speech-to-Text (ASR)
```
Primary: AWS Transcribe Streaming
  - API: boto3 (transcribe.start_stream_transcription)
  - Free Tier: 250 minutes/month (12 months)
  - Pricing: $0.0001 per second after free tier (~$0.36/hour)
  - Latency: 1–2s (streaming mode)
  - Language: en-US (default), hin (Hindi)
  - Vocabulary: Can add custom vocabulary (optional for numbers, company names)

Alternative: Google Cloud Speech-to-Text
  - Free Tier: 60 minutes/month
  - Pricing: $0.006 per 15 seconds after free tier (~$1.44/hour)
  - Latency: 200–500ms (streaming mode)
  - Language: Same as AWS
  - Decision: AWS Transcribe preferred (higher free tier, better pricing)

Accuracy:
  - Expected: ~85% for clear speech
  - Challenges: Code-mixed Hindi/English, background noise, accents
  - Mitigation: Pre-process with language detection, apply confidence threshold (>0.5)
```

### Text-to-Speech (TTS)
```
Primary: Google Cloud Text-to-Speech
  - API: google.cloud.texttospeech.TextToSpeechClient
  - Free Tier: 1M characters/month
  - Pricing: $4 per 1M characters after free tier
  - Latency: ~500ms (REST API)
  - Voices: Multiple standard + neural voices for English + Hindi
  - Quality: Excellent naturalness
  - Speaker Embedding: Not supported (use speaker selection instead)

Alternative: ElevenLabs (Future)
  - Free Tier: 10K characters/month
  - Pricing: $5–99/month for voice cloning
  - Latency: ~200ms (websocket streaming)
  - Speaker Cloning: Yes (high quality, proprietary)
  - Cost: Higher, but best-in-class voice quality

MVP Strategy:
  - Use Google Cloud TTS with standard Indian English/Hindi voices
  - Store speaker embedding (512-dim vector) for user identification (not used in v1 for TTS)
  - Upgrade to Coqui XTTS v2 (self-hosted GPU) in v1.1 for voice cloning
```

### Notion API
```
Endpoint: https://api.notion.com/v1
  - Library: notion-client (Python)
  - Authentication: Notion API token (Bearer token in Authorization header)
  - Rate Limit: 3 requests/second (commercial plan)

Operations:
  - Create database entry (databases/{database_id}/query)
  - Update page (pages/{page_id})
  - Create page (pages with parent.database_id)

Meeting Note Structure in Notion:
  - Title: "Call - {date} {user1} ↔ {user2}"
  - Properties:
    - Date: timestamp
    - Participants: multi-select
    - Language Pair: en-hi
    - Transcript: text field (paginated if large)
    - Key Decisions: multi-line text
    - Follow-ups: checkbox list (assignee, task, deadline)
    - Guardrail Audit: list of held/sanitized items (redacted)
  - Content: Markdown-formatted transcript with timestamps

PII Masking Before Sync:
  - Redact phone numbers: \+?1?\d{10} → [PHONE]
  - Redact emails: [a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,} → [EMAIL]
  - Redact SSN/tax ID: \d{3}-\d{2}-\d{4} → [ID]
  - Redact credit card: \d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4} → [CARD]
```

### Profanity Detection & Sanitization
```
Approach: Multilingual Lexicon + LLM Rewrite

Step 1: Lexicon Check
  - Library: better-profanity (English) + custom Hindi/Hinglish lexicon
  - Lexicon: Curated list of abusive terms (English + Hindi + Hinglish transliteration)
  - Output: Flag text if match found, severity (low/medium/high)

Step 2: LLM Rewrite (if flagged)
  - Trigger: Confidence > threshold (0.7)
  - Prompt: "Rewrite this in professional tone: {flagged_text}"
  - Model: Use lightweight API (OpenAI gpt-3.5-turbo, or local distilled model)
  - Cost: ~$0.002 per 1K tokens (monitored to stay within budget)
  - Fallback: If API fails, use template replacements (e.g., "you're annoying" → "I disagree with your point")

Custom Lexicon Management:
  - Store in DB: table profanity_terms (term, language, severity, replacement)
  - User override: Allow users to disable profanity filter per call
```

---

## Development Tools

### Version Control & Repository
```
Git: github.com/tonalai/tonal
  - Main branch: production-ready code
  - Develop branch: integration branch for features
  - Feature branches: feature/task-{number}-{description}
  - Commit message format: "[Task {N}] Brief description"

.gitignore:
  - __pycache__/, *.pyc, *.egg-info/
  - .env, .env.local, .env.*.local
  - node_modules/, dist/
  - .DS_Store (macOS)
  - *.log
```

### Local Development Environment
```
Backend Setup:
  1. Clone repo
  2. python3.11 -m venv venv
  3. source venv/bin/activate (or venv\Scripts\activate on Windows)
  4. pip install -r requirements.txt
  5. cp .env.example .env
  6. python manage.py migrate
  7. python manage.py runserver 0.0.0.0:8000
  
Frontend (Extension) Setup:
  1. cd frontend/
  2. npm install
  3. npm run build
  4. Load dist/ as unpacked extension in Chrome (chrome://extensions)
  
Services (Docker):
  docker-compose up -d (PostgreSQL + Redis)

Testing:
  Backend: pytest tests/ (or python manage.py test)
  Frontend: jest tests/
  E2E: Python + Selenium (optional)
```

### Testing Framework
```
Backend:
  - unittest (Django's TestCase)
  - pytest (advanced fixtures, parametrization)
  - pytest-django plugin
  - Coverage: pytest-cov (target: >80% coverage)
  - Mocking: unittest.mock, responses (for HTTP mocking)

Frontend:
  - Jest (snapshot testing, unit tests)
  - React Testing Library (component testing)
  - Chrome Extension testing: manual + automated via Puppeteer

Load Testing:
  - locust (simulate concurrent users)
  - Script: locustfile.py with TaskSet for call workflow
```

### Code Quality
```
Linting:
  - Backend: flake8, pylint, black (formatter)
  - Frontend: ESLint, Prettier
  - Pre-commit hook: Run linters on git push

Security:
  - Backend: bandit (Python security scanner)
  - Frontend: npm audit (dependency vulnerabilities)
  - Secrets: Use AWS Secrets Manager or environment variables (never hardcode)
```

---

## Technology Decisions & Rationale

### Why Django + DRF?
| Aspect | Django | Alternatives |
|--------|--------|--------------|
| **Learning Curve** | Moderate (batteries-included) | FastAPI (steep), Flask (too lightweight for MVP scope) |
| **Ecosystem** | Excellent (auth, ORM, admin) | FastAPI (modern but smaller ecosystem) |
| **Deployment** | Battle-tested (thousands of production deployments) | Rust/Go (overkill for MVP) |
| **Team Familiarity** | Assumed high (Python shops love Django) | Unknown |

### Why Uvicorn + Channels over Gunicorn?
- **Gunicorn** = WSGI only (HTTP sync), no WebSocket support
- **Uvicorn** = ASGI (async), native WebSocket support via Django Channels
- **Trade-off:** Requires Redis channel layer (additional infrastructure)

### Why Google Cloud TTS (not Coqui XTTS v2)?
| Aspect | Google Cloud TTS | Coqui XTTS v2 |
|--------|------------------|---------------|
| **Latency** | ~500ms (managed) | 2–5s (GPU required) |
| **Quality** | Excellent (neural) | Good (but slower) |
| **Voice Cloning** | Not native (speaker selection) | Yes (via embeddings) |
| **Cost (MVP)** | 1M chars free/month | Free (self-hosted) |
| **Infrastructure** | Fully managed | Requires GPU instance |
| **MVP Target** | ✓ Fast, reliable, free tier | ✗ Requires GPU setup |

**Decision:** Google Cloud TTS for MVP, Coqui XTTS v2 upgrade path for v1.1 (once GPU hosting is funded/validated).

### Why Lexicon + LLM for Profanity?
- **TextRank** = Extractive algorithm (summarization), not a classifier (inappropriate for abuse detection)
- **Lexicon alone** = Fast but high false negatives (misses rephrased abuse)
- **LLM alone** = High cost, slow, overkill
- **Lexicon + LLM** = Fast path (lexicon), fallback (LLM for edge cases), cost-effective

### Why Redis (not MongoDB or PostgreSQL for caching)?
- **In-memory speed** = Sub-millisecond latency (critical for real-time pipeline)
- **Data structure support** = Strings, hashes, sets, lists (flexible)
- **Django Channels** = Native Redis support (channel layer)
- **Trade-off:** Volatile (data lost on restart), but acceptable for caching/sessions

---

## Production Checklist

Before deploying to production:
- [ ] All environment variables configured (DATABASE_URL, SECRET_KEY, API tokens)
- [ ] DEBUG = False in settings.py
- [ ] ALLOWED_HOSTS updated (production domain)
- [ ] CORS configured for Chrome extension domain
- [ ] SSL certificate installed (AWS ACM)
- [ ] Database migrations applied
- [ ] Celery workers running (at least 2 for redundancy)
- [ ] Redis cluster healthy (or single instance with auto-restart)
- [ ] Monitoring/alerts configured (CloudWatch or DataDog)
- [ ] Backups scheduled (RDS automated snapshots)
- [ ] Rate limiting configured (DRF Throttle classes)
- [ ] Logging aggregation configured (CloudWatch Logs)
- [ ] Health check endpoint passing
- [ ] All tests passing (CI/CD pipeline green)
