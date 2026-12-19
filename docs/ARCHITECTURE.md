# Tonal MVP - System Architecture

## Table of Contents
1. [High-Level System Diagram](#high-level-system-diagram)
2. [Component Breakdown](#component-breakdown)
3. [Data Flow Diagrams](#data-flow-diagrams)
4. [Database Schema](#database-schema)
5. [WebSocket Protocol](#websocket-protocol)
6. [Error Handling & Fallbacks](#error-handling--fallbacks)
7. [Scalability & Performance](#scalability--performance)
8. [Security & Data Privacy](#security--data-privacy)

---

## High-Level System Diagram

```
┌─────────────────────────────────────────────────────────────────────┐
│                           USER BROWSER                               │
│                                                                       │
│  ┌────────────────────────────────────────────────────────────────┐ │
│  │                   Google Meet Tab                              │ │
│  │  User speaks English/Hindi → browser captures audio           │ │
│  └────────────────────────────────────────────────────────────────┘ │
│                                                                       │
│  ┌────────────────────────────────────────────────────────────────┐ │
│  │            Tonal Chrome Extension (Manifest V3)               │ │
│  │  ┌────────────────────────────────────────────────────────┐  │ │
│  │  │ Popup/Options UI (React)                              │  │ │
│  │  │ • Language pair selector (EN/HI)                      │  │ │
│  │  │ • Guardrail toggles (3 switches)                      │  │ │
│  │  │ • Post-call note approval UI                          │  │ │
│  │  └────────────────────────────────────────────────────────┘  │ │
│  │                          ↕                                     │ │
│  │  ┌────────────────────────────────────────────────────────┐  │ │
│  │  │ Background Service Worker (TypeScript)                │  │ │
│  │  │ • WebSocket client                                    │  │ │
│  │  │ • Audio capture via chrome.tabCapture                │  │ │
│  │  │ • Audio preprocessing (resampling, chunking)         │  │ │
│  │  └────────────────────────────────────────────────────────┘  │ │
│  └────────────────────────────────────────────────────────────────┘ │
│                          ↕ WebSocket (TLS)                           │
│                    (16-bit PCM, 16kHz chunks)                       │
└─────────────────────────────────────────────────────────────────────┘
                            │
                            │ wss://backend.tonal.ai/ws/call/{call_id}/
                            │
┌─────────────────────────────────────────────────────────────────────┐
│                      AWS BACKEND SERVICES                            │
│                                                                       │
│  ┌────────────────────────────────────────────────────────────────┐ │
│  │            Django Backend (ASGI - Uvicorn)                    │ │
│  │            (Lightsail or ECS)                                 │ │
│  │                                                                │ │
│  │  ┌─────────────────────────────────────────────────────────┐ │ │
│  │  │  Django Channels Consumer (Real-Time Pipeline)         │ │ │
│  │  │                                                         │ │ │
│  │  │  ┌──────────────────────────────────────────────────┐ │ │ │
│  │  │  │ INPUT: Audio chunks from extension              │ │ │ │
│  │  │  └──────────────────────────────────────────────────┘ │ │ │
│  │  │                        ↓                              │ │ │
│  │  │  ┌──────────────────────────────────────────────────┐ │ │ │
│  │  │  │ ASR (AWS Transcribe Streaming)                 │ │ │ │
│  │  │  │ Language: en-US or hi-IN                        │ │ │ │
│  │  │  │ Latency: 1–2s                                   │ │ │ │
│  │  │  │ Output: {text, confidence, is_final}           │ │ │ │
│  │  │  └──────────────────────────────────────────────────┘ │ │ │
│  │  │                        ↓                              │ │ │
│  │  │  ┌──────────────────────────────────────────────────┐ │ │ │
│  │  │  │ Translation (AWS Translate)                     │ │ │ │
│  │  │  │ Pairs: en→hi, hi→en                             │ │ │ │
│  │  │  │ Latency: ~300ms                                 │ │ │ │
│  │  │  │ Cache: Redis (30-day TTL)                       │ │ │ │
│  │  │  │ Fallback: Helsinki-NLP OPUS MT (en-hi)         │ │ │ │
│  │  │  └──────────────────────────────────────────────────┘ │ │ │
│  │  │                        ↓                              │ │ │
│  │  │  ┌──────────────────────────────────────────────────┐ │ │ │
│  │  │  │ Guardrails Processing (Synchronous)            │ │ │ │
│  │  │  │ • Sensitive Data Detector (regex)              │ │ │ │
│  │  │  │   → Hold & await approval (timeout: 30s)       │ │ │ │
│  │  │  │ • Register Adjuster (formal/informal)          │ │ │ │
│  │  │  │   → Rephrase text                              │ │ │ │
│  │  │  │ • Profanity Detector (lexicon + LLM)           │ │ │ │
│  │  │  │   → Sanitize text                              │ │ │ │
│  │  │  │ Latency: ~100ms (or +200ms if LLM)             │ │ │ │
│  │  │  │ Output: {processed_text, actions, holds}       │ │ │ │
│  │  │  │ Audit Log: GuardrailAction records             │ │ │ │
│  │  │  └──────────────────────────────────────────────────┘ │ │ │
│  │  │                        ↓                              │ │ │
│  │  │  ┌──────────────────────────────────────────────────┐ │ │ │
│  │  │  │ TTS (Google Cloud Text-to-Speech)              │ │ │ │
│  │  │  │ Language: en-IN or hi-IN                        │ │ │ │
│  │  │  │ Latency: ~500ms                                 │ │ │ │
│  │  │  │ Audio: 16-bit PCM, 16kHz                        │ │ │ │
│  │  │  │ Output: Streamed audio chunks                   │ │ │ │
│  │  │  └──────────────────────────────────────────────────┘ │ │ │
│  │  │                        ↓                              │ │ │
│  │  │  ┌──────────────────────────────────────────────────┐ │ │ │
│  │  │  │ OUTPUT: Audio chunks → extension via WebSocket  │ │ │ │
│  │  │  │ Extension plays audio locally (preview mode v1) │ │ │ │
│  │  │  └──────────────────────────────────────────────────┘ │ │ │
│  │  │                                                       │ │ │
│  │  │  Latency Budget (End-to-End):                        │ │ │
│  │  │  • ASR: 1–2s                                        │ │ │
│  │  │  • Translation: 0.3s                                │ │ │
│  │  │  • Guardrails: 0.1s (or +0.2s for LLM)            │ │ │
│  │  │  • TTS: 0.5s                                        │ │ │
│  │  │  • Network: 0.2s (round-trip)                      │ │ │
│  │  │  = ~2.1s total (acceptable for MVP)               │ │ │
│  │  └─────────────────────────────────────────────────────┘ │ │
│  │                                                           │ │
│  │  ┌─────────────────────────────────────────────────────┐ │ │
│  │  │  Post-Call Async Tasks (Celery Workers)            │ │ │
│  │  │  • Extract speaker embedding from voice sample     │ │ │
│  │  │  • Generate meeting notes (heuristic extraction)   │ │ │
│  │  │  • Sync approved notes to Notion                   │ │ │
│  │  └─────────────────────────────────────────────────────┘ │ │
│  └────────────────────────────────────────────────────────────────┘ │
│                          ↓                                           │
│  ┌────────────────────────────────────────────────────────────────┐ │
│  │                   Data Layer                                    │ │
│  │                                                                │ │
│  │  ┌──────────────────────────────────────────────────────────┐ │ │
│  │  │ PostgreSQL (AWS RDS)                                    │ │ │
│  │  │ • Users, Call metadata, GuardrailSettings              │ │ │
│  │  │ • Transcriptions, MeetingNotes, GuardrailActions       │ │ │
│  │  │ • VoiceProfiles (speaker embeddings)                  │ │ │
│  │  └──────────────────────────────────────────────────────────┘ │ │
│  │                                                                │ │
│  │  ┌──────────────────────────────────────────────────────────┐ │ │
│  │  │ Redis (Elasticache or standalone)                       │ │ │
│  │  │ • Django Channels layer (WebSocket)                     │ │ │
│  │  │ • Translation cache                                     │ │ │
│  │  │ • Session store (optional)                              │ │ │
│  │  └──────────────────────────────────────────────────────────┘ │ │
│  │                                                                │ │
│  │  ┌──────────────────────────────────────────────────────────┐ │ │
│  │  │ AWS S3                                                  │ │ │
│  │  │ • Voice sample uploads (voice.wav files)               │ │ │
│  │  │ • Call recordings (future feature)                      │ │ │
│  │  └──────────────────────────────────────────────────────────┘ │ │
│  └────────────────────────────────────────────────────────────────┘ │
│                          ↓                                           │
│  ┌────────────────────────────────────────────────────────────────┐ │
│  │             External API Integration                           │ │
│  │                                                                │ │
│  │  AWS Transcribe → Speech-to-Text (streaming)                 │ │
│  │  AWS Translate → Machine Translation                         │ │
│  │  Google Cloud TTS → Text-to-Speech                          │ │
│  │  Notion API → Meeting note sync                             │ │
│  │  Optional: OpenAI API (for LLM-based profanity rewrite)    │ │
│  └────────────────────────────────────────────────────────────────┘ │
│                                                                       │
│  ┌────────────────────────────────────────────────────────────────┐ │
│  │             Monitoring & Logging                               │ │
│  │                                                                │ │
│  │  AWS CloudWatch                                              │ │
│  │  • Request logs (JSON structured)                           │ │
│  │  • Latency metrics (per stage)                              │ │
│  │  • Error rates & exceptions                                │ │
│  │  • Cost tracking (API call counts)                          │ │
│  │  • Alarms: latency >3s, error rate >5%, DB connection pool │ │
│  └────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Component Breakdown

### Frontend Layer (Chrome Extension)

| Component | Responsibility | Technology |
|-----------|-----------------|------------|
| **Popup UI** | Language pair selector, guardrail toggles, call controls | React + TypeScript |
| **Options Page** | User settings, voice sample upload, guardrail customization | React |
| **Background Service Worker** | WebSocket lifecycle, message routing, auth token storage | TypeScript |
| **Content Script** | Monitor Google Meet call status (optional in v1) | TypeScript |
| **Audio Capture** | Capture browser audio via chrome.tabCapture | Web Audio API |
| **Audio Processor** | Resample to 16kHz, chunk into 20ms frames, convert to 16-bit PCM | Web Audio API + ScriptProcessorNode |
| **WebSocket Client** | Bidirectional streaming with backend | Native WebSocket API |

### Backend Layer (Django + ASGI)

| Component | Responsibility | Technology |
|-----------|-----------------|------------|
| **Django App (Core)** | Models (User, Call, VoiceProfile, etc.) | Django ORM |
| **API (REST)** | Authentication, settings management, metrics endpoints | Django REST Framework |
| **Django Channels Consumer** | WebSocket handler, real-time pipeline orchestration | Django Channels |
| **ASR Service** | Streaming speech-to-text via AWS Transcribe | boto3 (AWS SDK) |
| **Translation Service** | Translate text EN→HI/HI→EN with caching and fallback | boto3 + HuggingFace |
| **Guardrail Processor** | Apply sensitive data, register, and profanity rules | Python regex + optional LLM |
| **TTS Service** | Synthesize speech with speaker embedding (future) | google-cloud-texttospeech |
| **Meeting Notes Generator** | Extract decisions & follow-ups, generate JSON | Python regex + heuristics |
| **Notion Sync Service** | Sync notes to Notion with PII masking | notion-client (Python) |
| **Celery Tasks** | Async jobs (embedding extraction, note generation, Notion sync) | Celery + Redis |

### Data Layer

| Component | Responsibility | Technology |
|-----------|-----------------|------------|
| **PostgreSQL Database** | Persistent storage for users, calls, notes, settings | PostgreSQL 14+ |
| **Redis Cache** | WebSocket channel layer, translation cache, session store | Redis 7+ |
| **AWS S3** | Voice sample storage, optional call recordings | AWS S3 |

### External Services (APIs)

| Service | Purpose | Pricing | Latency | Fallback |
|---------|---------|---------|---------|----------|
| **AWS Transcribe** | Speech-to-text | Free tier: 250 min/mo | 1–2s | Local Whisper (future) |
| **AWS Translate** | Machine translation | Free tier: 2M chars/mo | ~300ms | Helsinki-NLP OPUS MT |
| **Google Cloud TTS** | Text-to-speech | Free tier: 1M chars/mo | ~500ms | Coqui XTTS v2 (self-hosted, future) |
| **Notion API** | Note sync | Free (Notion account required) | ~200ms | Retry with backoff |
| **OpenAI API** | LLM rewrite (optional profanity) | Pay-per-token | ~500ms | Simple profanity.censor() |

---

## Data Flow Diagrams

### Call Initiation Flow

```
1. User logs in
   ↓
2. Extension popup displays
   ↓
3. User selects language pair (EN/HI) and guardrails (toggles)
   ↓
4. User clicks "Start Tonal"
   ↓
5. Background worker calls chrome.tabCapture to start capturing Google Meet audio
   ↓
6. WebSocket connects to backend: wss://backend.tonal.ai/ws/call/{call_id}/
   ↓
7. Backend creates Call record (status: active)
   ↓
8. Backend emits "ready" message to extension via WebSocket
   ↓
9. Extension begins streaming audio chunks (16-bit PCM, 16kHz)
```

### Real-Time Audio Processing Flow

```
Extension (20ms audio chunk) 
   ↓
   └→ WebSocket message (binary data)
       ↓
       Backend Django Channels Consumer receives chunk
       ↓
       Buffer in asyncio.Queue
       ↓
       ASR Service (AWS Transcribe Streaming)
       └→ Yields {text, confidence, is_final}
           ↓
           [IF is_final]
           ↓
           Translation Service (AWS Translate or fallback)
           └→ translated_text
               ↓
               Guardrail Processor
               ├→ Sensitive Data Detector (regex)
               │  ├→ [IF MATCH] Send hold notification, await approval (30s timeout)
               │  │  └→ [IF TIMEOUT] Skip TTS, log warning
               │  │  └→ [IF APPROVED] Proceed to next
               │  └→ [IF NO MATCH] Proceed to next
               ├→ Register Adjuster (heuristic)
               │  └→ Rephrase if needed
               └→ Profanity Detector (lexicon + LLM)
                  └→ Sanitize if needed
                      ↓
                      TTS Service (Google Cloud Text-to-Speech)
                      └→ Audio bytes (16-bit PCM, 16kHz)
                          ↓
                          Base64 encode
                          ↓
                          WebSocket message → Extension
                          ↓
                          Extension decodes and plays audio (local preview)
                          ↓
                          User hears translated speech in their voice (future with embeddings)
                          ↓
                          [FOR NEXT TURN] Repeat from top
```

### Post-Call Flow

```
User clicks "End Call"
   ↓
Backend stops ASR stream, closes WebSocket
   ↓
Backend retrieves all Transcription records for this call
   ↓
Celery Task: Extract speaker embedding from user's voice sample
   ├→ Load audio file from S3
   ├→ Run Coqui speaker encoder
   └→ Store 512-dim embedding in DB
       ↓
Celery Task: Generate meeting notes
   ├→ Compile transcript (original + translated)
   ├→ Extract decisions (heuristic: decision keywords)
   ├→ Extract follow-ups (heuristic: action item keywords)
   └→ Store MeetingNote record (approval_status: pending)
       ↓
Extension receives "call_ended" message
   ↓
Extension popup displays meeting note draft:
   ├→ Full transcript (editable)
   ├→ Decisions (editable)
   ├→ Follow-ups (editable)
   └→ Guardrail audit trail (non-editable)
       ↓
User reviews and approves
   ↓
MeetingNote approval_status → approved
   ↓
Celery Task: Sync to Notion
   ├→ Mask PII (phone, email, SSN, credit card)
   ├→ Create Notion page in database
   └→ Store Notion page link in MeetingNote record
       ↓
Backend sends confirmation to extension
   ↓
Extension displays "Synced to Notion ✓"
```

---

## Database Schema

```sql
-- Users
CREATE TABLE core_user (
    id BIGSERIAL PRIMARY KEY,
    email VARCHAR(255) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Voice profiles (speaker embeddings)
CREATE TABLE core_voiceprofile (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT UNIQUE REFERENCES core_user(id) ON DELETE CASCADE,
    embedding_vector JSONB,  -- 512-dim float array
    audio_sample_path VARCHAR(255),
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Calls
CREATE TABLE calls_call (
    id UUID PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES core_user(id) ON DELETE CASCADE,
    start_time TIMESTAMP DEFAULT NOW(),
    end_time TIMESTAMP,
    source_language VARCHAR(10) DEFAULT 'en',
    target_language VARCHAR(10) DEFAULT 'hi',
    status VARCHAR(20) DEFAULT 'active',  -- active, ended, error
    created_at TIMESTAMP DEFAULT NOW()
);

-- Guardrail settings
CREATE TABLE core_guardrailsettings (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT UNIQUE REFERENCES core_user(id) ON DELETE CASCADE,
    sensitive_data_enabled BOOLEAN DEFAULT TRUE,
    register_enabled BOOLEAN DEFAULT TRUE,
    profanity_enabled BOOLEAN DEFAULT TRUE,
    hold_timeout_seconds INT DEFAULT 30,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Transcriptions
CREATE TABLE calls_transcription (
    id BIGSERIAL PRIMARY KEY,
    call_id UUID NOT NULL REFERENCES calls_call(id) ON DELETE CASCADE,
    timestamp TIMESTAMP DEFAULT NOW(),
    original_text TEXT NOT NULL,
    translated_text TEXT NOT NULL,
    source_language VARCHAR(10),
    target_language VARCHAR(10),
    confidence FLOAT DEFAULT 0.5,
    is_final BOOLEAN DEFAULT FALSE
);

-- Guardrail actions (audit trail)
CREATE TABLE calls_guardrailaction (
    id BIGSERIAL PRIMARY KEY,
    call_id UUID NOT NULL REFERENCES calls_call(id) ON DELETE CASCADE,
    original_text TEXT NOT NULL,
    action_type VARCHAR(20),  -- hold, sanitize, rephrase
    reason VARCHAR(100),  -- sensitive_data, profanity, register
    result_text TEXT NOT NULL,
    user_approved BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT NOW()
);

-- Meeting notes
CREATE TABLE calls_meetingnote (
    id BIGSERIAL PRIMARY KEY,
    call_id UUID NOT NULL UNIQUE REFERENCES calls_call(id) ON DELETE CASCADE,
    transcript_json JSONB NOT NULL,  -- {original, translated, timestamp}[]
    decisions JSONB,  -- {text, speaker, timestamp}[]
    follow_ups JSONB,  -- {text, assignee, deadline, completed}[]
    approval_status VARCHAR(20) DEFAULT 'pending',  -- pending, approved, rejected
    notion_page_id VARCHAR(255),  -- Notion page ID after sync
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Index for fast queries
CREATE INDEX idx_call_user_start ON calls_call(user_id, start_time DESC);
CREATE INDEX idx_transcription_call ON calls_transcription(call_id, timestamp);
CREATE INDEX idx_guardrailaction_call ON calls_guardrailaction(call_id, created_at DESC);
CREATE INDEX idx_meetingnote_approval ON calls_meetingnote(approval_status);
```

---

## WebSocket Protocol

### Connection & Authentication

**Message (Extension → Backend):**
```json
{
  "type": "auth",
  "token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "sourceLang": "en",
  "targetLang": "hi",
  "guardrails": {
    "sensitiveData": true,
    "register": true,
    "profanity": true
  }
}
```

**Response (Backend → Extension):**
```json
{
  "type": "ready",
  "callId": "550e8400-e29b-41d4-a716-446655440000",
  "status": "connected"
}
```

### Audio Streaming

**Binary Message (Extension → Backend):**
```
Raw 16-bit PCM audio chunk (1024 bytes, ~20ms @ 16kHz)
```

### Transcription Update

**Message (Backend → Extension):**
```json
{
  "type": "transcription",
  "text": "My phone number is 9876543210",
  "confidence": 0.95,
  "is_final": true,
  "timestamp": 1234567890.123
}
```

### Guardrail Hold

**Message (Backend → Extension):**
```json
{
  "type": "guardrail_hold",
  "originalText": "My phone number is 9876543210",
  "translatedText": "मेरा फोन नंबर 9876543210 है",
  "holdReason": "sensitive_data",
  "holdTimeout": 30
}
```

**Response (Extension → Backend - Approval):**
```json
{
  "type": "guardrail_approval",
  "holdId": "action-123",
  "approved": true
}
```

### TTS Audio Stream

**Message (Backend → Extension):**
```json
{
  "type": "tts",
  "audio": "//NExAAiYAP4AGABiAAX...",  // Base64-encoded PCM
  "timestamp": 1234567890.456,
  "isComplete": false
}
```

**Last Chunk:**
```json
{
  "type": "tts",
  "audio": "//NExAAiYAP4AGABiAAX...",
  "timestamp": 1234567890.567,
  "isComplete": true
}
```

### Call End

**Message (Extension → Backend):**
```json
{
  "type": "end_call"
}
```

**Response (Backend → Extension):**
```json
{
  "type": "call_ended",
  "callId": "550e8400-e29b-41d4-a716-446655440000",
  "transcriptCount": 42,
  "totalDuration": 1234
}
```

### Error Message

**Message (Backend → Extension):**
```json
{
  "type": "error",
  "code": "asr_failed",
  "message": "AWS Transcribe service unavailable",
  "retryable": true
}
```

---

## Error Handling & Fallbacks

### ASR Failure
```
AWS Transcribe error
  ↓
  Retry with exponential backoff (3 max)
  ↓
  [IF 3 RETRIES FAIL]
  ↓
  Fallback: Send to extension → "ASR temporarily unavailable"
  ↓
  User can manually type/submit text
```

### Translation Failure
```
AWS Translate error or quota exceeded
  ↓
  Retry (1 time)
  ↓
  [IF FAIL]
  ↓
  Fallback: Helsinki-NLP OPUS MT (self-hosted)
  ↓
  [IF OPUS FAIL]
  ↓
  Return original text, log warning
```

### TTS Failure
```
Google Cloud TTS error
  ↓
  Retry (1 time)
  ↓
  [IF FAIL]
  ↓
  Skip TTS, log warning
  ↓
  Send transcription-only result to extension
```

### Guardrail Hold Timeout
```
User doesn't approve within 30s
  ↓
  Auto-fail hold
  ↓
  Skip TTS, log timeout
  ↓
  Send notification to extension: "Hold expired, skipping TTS"
```

### WebSocket Connection Loss
```
Connection drops
  ↓
  Client attempts reconnect with exponential backoff (3s, 6s, 12s, 30s)
  ↓
  [IF RECONNECTED] Resume streaming
  ↓
  [IF 4 RETRIES FAIL] Stop call, notify user
```

---

## Scalability & Performance

### Concurrency Model

**Frontend (Extension):**
- Single WebSocket connection per call
- Audio processing in browser (non-blocking Web Audio API)

**Backend (Django Channels):**
- One consumer per WebSocket connection
- Async/await for non-blocking I/O
- Real-time pipeline runs in event loop (not threaded)

**Task Queue (Celery):**
- 4 workers (default, scale horizontally with AWS auto-scaling)
- Each task (embedding, notes, Notion sync) is independent
- No dependency between tasks → parallelizable

### Scaling Limits (MVP)

| Component | Limit | Bottleneck |
|-----------|-------|-----------|
| **Django Backend (t3.micro)** | 10–20 concurrent calls | CPU + RAM |
| **PostgreSQL (t3.micro)** | 20–30 concurrent connections | Connection pool |
| **Redis (t3.micro)** | 1,000+ ops/sec | Memory |
| **AWS Transcribe (free tier)** | 250 min/mo | Quota |
| **AWS Translate (free tier)** | 2M chars/mo | Quota |
| **Google Cloud TTS (free tier)** | 1M chars/mo | Quota |

### Performance Optimization Strategies

1. **Caching:**
   - Translation cache (Redis): reduce redundant API calls
   - Speaker embedding cache: re-use for each user
   - TTS model caching (future): load once per server

2. **Batching:**
   - Batch Celery tasks (e.g., sync 10 notes to Notion per request)
   - Batch DB inserts for high-volume transcriptions

3. **Compression:**
   - Compress audio before sending (future: Opus codec)
   - Compress JSON responses (gzip middleware)

4. **Load Balancing (Post-MVP):**
   - Use AWS ALB to distribute across multiple backend instances
   - Use CloudFront CDN for static assets

5. **Model Optimization:**
   - Quantization of Coqui speaker encoder (reduce model size)
   - Distilled profanity classifier (instead of full LLM)

---

## Security & Data Privacy

### Authentication & Authorization

```
User Flow:
  1. Register: email + password → create account
  2. Login: POST /api/auth/login → receive access + refresh JWT tokens
  3. Access Token: Include in Authorization header (Bearer <token>)
  4. Refresh Token: Renew access token (15 min TTL, 7 day refresh TTL)
  5. Protected Endpoints: Check JWT, verify user_id matches resource owner
```

### Data Encryption

**In Transit:**
- TLS 1.3 for all HTTP/WebSocket connections
- SSL certificate from AWS ACM (free)

**At Rest:**
- PostgreSQL encryption (AWS RDS encryption enabled)
- S3 encryption (AES-256 default)
- Voice samples: encrypted in S3, deleted after speaker embedding extracted

### PII Masking

Before syncing to Notion:
```python
# Phone numbers: +1 234 567 8900 → [PHONE]
# Emails: user@example.com → [EMAIL]
# SSN: 123-45-6789 → [ID]
# Credit cards: 1234 5678 9012 3456 → [CARD]
```

### Sensitive Data Holds

Sensitive data detected during calls:
- Automatically held (not synthesized/sent over internet)
- User manually approves before speaking
- Audit trail logged (original + redacted text)
- Not stored in raw form in Notion

### API Rate Limiting

Prevent abuse:
```python
# Backend rate limits (DRF Throttle):
# - Per-user: 1,000 requests/hour
# - Per-IP: 10,000 requests/hour
# - Per-endpoint: Varies (e.g., /api/translate: 100 req/min)
```

### Secret Management

```
Stored in AWS Secrets Manager or environment variables:
- DATABASE_URL (PostgreSQL connection string)
- REDIS_URL
- SECRET_KEY (Django signing key)
- AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY
- GOOGLE_CLOUD_TTS_API_KEY
- NOTION_API_TOKEN
- OpenAI API key (optional)

NEVER committed to git (use .env.example template)
```

### Logging & Audit Trail

```
All sensitive operations logged to CloudWatch:
- User login/logout
- Guardrail holds and approvals
- API calls to external services
- Data sync to Notion
- Errors and exceptions

Logs retained: 30 days (configurable)
```

### GDPR & Data Retention

```
User data deletion:
- User requests deletion → soft delete (flag as deleted)
- Hard delete after 90 days (compliance window)
- Voice samples deleted immediately after embedding extraction
- Transcriptions deleted when call deleted

Call recordings (future): encrypted, auto-delete after 90 days
```

---

## Deployment Architecture (AWS)

### Lightsail (Simplest MVP)

```
┌─ AWS Lightsail Instance (ubuntu-22.04, 2GB RAM, 1vCPU)
│
├─ Docker Engine
│  ├─ Container: Django Backend (Uvicorn)
│  │  └─ Port 8000
│  ├─ Container: PostgreSQL 14
│  │  └─ Port 5432
│  ├─ Container: Redis 7
│  │  └─ Port 6379
│  └─ Container: Celery Worker
│     └─ 4 concurrent tasks
│
├─ AWS Certificate Manager (SSL cert)
│
└─ Route53 (DNS)
```

### Blue-Green Deployment (Docker Compose + Nginx)

Production deployments use **zero-downtime Blue-Green switching** behind an Nginx reverse proxy (`docker-compose.prod.yml` + `deploy/scripts/blue-green-deploy.sh`):

```
                    Client / Chrome Extension
                               │
                     HTTP + WebSocket (TLS)
                               │
                   ┌───────────▼───────────┐
                   │   Nginx Reverse Proxy │
                   │ active-upstream.conf  │
                   └─────┬───────────┬─────┘
         (active traffic)│           │(idle / standby)
             ┌───────────▼───┐   ┌───▼───────────┐
             │ backend-blue  │   │ backend-green │
             │ (Uvicorn ASGI)│   │ (Uvicorn ASGI)│
             └───────┬───────┘   └───────┬───────┘
                     └─────────┬─────────┘
             ┌─────────────────┼─────────────────┐
             │                 │                 │
     ┌───────▼───────┐ ┌───────▼───────┐ ┌───────▼───────┐
     │ PostgreSQL 14 │ │    Redis 7    │ │ Celery Worker │
     └───────────────┘ └───────────────┘ └───────────────┘
```

**Cutover flow:**
1. Identify the active slot (`blue` or `green`) from `deploy/nginx/active-upstream.conf`.
2. Build/pull the new image for the **idle** slot.
3. Run backward-compatible database migrations once via `docker compose run --rm backend-<idle> python manage.py migrate --noinput`.
4. Start the idle slot container and poll `GET /api/health/` (verifies live DB + Redis ping).
5. Swap `active-upstream.conf`, validate with `nginx -t`, and run `nginx -s reload` (zero dropped requests).
6. Refresh the Celery worker and stop the previous slot (retained for instant rollback via `--rollback`).

**Rollback:** `./deploy/scripts/blue-green-deploy.sh --rollback` brings up the previous slot, checks `/api/health/`, and switches Nginx back.

**Migration discipline:** Use expand-and-contract migrations so both blue and green can safely share PostgreSQL during cutover.

### ECS (Production Scale - Post-MVP)

```
┌─ AWS ECS Cluster
│
├─ Task Definition 1: Django Backend
│  ├─ Uvicorn service (fargate, 2 GB RAM, 1 vCPU)
│  └─ Auto-scale: 2–10 tasks
│
├─ Task Definition 2: Celery Worker
│  ├─ 4 concurrent workers (fargate, 4 GB RAM, 2 vCPU)
│  └─ Auto-scale: 1–5 tasks
│
├─ Application Load Balancer (ALB)
│  ├─ Target group: ECS backend tasks
│  ├─ Health check: /api/health/
│  └─ SSL listener (port 443)
│
├─ AWS RDS
│  ├─ PostgreSQL 14 (db.t3.micro, 20GB)
│  ├─ Multi-AZ: disabled (MVP only)
│  └─ Automated snapshots: daily
│
├─ AWS Elasticache
│  ├─ Redis 7 (cache.t3.micro)
│  └─ Single node (no replication MVP)
│
├─ AWS S3
│  ├─ Voice samples bucket (private)
│  └─ Versioning enabled
│
└─ CloudWatch
   ├─ Logs (all containers)
   ├─ Alarms (latency, errors, DB)
   └─ Dashboard (key metrics)
```

---

## Monitoring & Alerting

### Key Metrics

```
Real-Time:
- API latency (p50, p95, p99)
- Error rate (%)
- Active connections
- Database connection pool usage

Per-Call:
- ASR latency
- Translation latency
- Guardrail processing time
- TTS latency
- Total round-trip time

Cost:
- API calls per hour (AWS Transcribe, Translate, TTS)
- Cost per call ($)
- Monthly spend projection

Quality:
- Guardrail hold frequency
- Profanity catch rate
- Sensitive data catch rate
```

### Alarms

```
Warning:
- API latency p95 > 2.5s
- Error rate > 1%
- DB connection pool > 15/20 available

Critical:
- API latency p95 > 3s
- Error rate > 5%
- DB connection pool > 18/20 available
- Redis connection lost
- Celery task failure rate > 10%
```

### Logs

```
CloudWatch Logs (JSON format):
{
  "timestamp": "2024-01-15T10:30:45.123Z",
  "level": "INFO",
  "component": "CallConsumer",
  "message": "ASR result received",
  "data": {
    "call_id": "550e8400-e29b-41d4-a716-446655440000",
    "asr_latency_ms": 1234,
    "text": "My phone number is...",
    "confidence": 0.95
  }
}
```

---

## Future Architecture Enhancements (v1.1+)

### Virtual Microphone Integration
```
Extension → Virtual Microphone (BlackHole/VB-Cable)
                    ↓
                Google Meet
                    ↓
            Other participants hear translated audio
```

### Local Speech Recognition
```
On-device ASR (Whisper.cpp for lower latency)
  vs.
AWS Transcribe (more accurate)
  → User toggle: "Use Local ASR" vs "Cloud ASR"
```

### Coqui XTTS v2 (Self-Hosted GPU)
```
AWS Lambda (timeout issue) ✗
AWS ECS + GPU instance (g4dn.xlarge) ✓
  - Cost: ~$0.50/hour
  - Latency: 0.5–1s (after optimization)
  - Voice cloning via speaker embeddings ✓
```

### Real-Time Transcript Display
```
Extension UI: Shows live transcript + translation
  User can verify accuracy before audio synthesis
  → Improves trust & catches errors
```

### Multi-Language Support
```
Current: en-US, hi-IN only
Future: Add EN/JA, EN/ZH, EN/ES, etc.
  → Reusable pipeline architecture
  → Different translation + TTS models per pair
```

### Conversation Analytics
```
Post-call dashboard:
  - Sentiment analysis (positive/negative/neutral)
  - Key topics extracted
  - Participant engagement score
  - Action items tracking (Notion integration)
```

---

## Disaster Recovery & Backup Strategy

### Database Backups
```
PostgreSQL RDS:
- Automated snapshots: Daily
- Backup retention: 30 days
- Restore time: <5 minutes
- Cross-region replication (optional, post-MVP)
```

### Voice Samples
```
S3 versioning enabled
  → Can restore deleted samples up to 30 days
S3 lifecycle policy:
  - Delete samples after 90 days (compliance)
```

### Configuration Backup
```
Infrastructure as Code (Terraform):
- All AWS resources defined in code
- Stored in git
- Can redeploy entire stack in <30 minutes
```

### Business Continuity
```
RTO (Recovery Time Objective): 1 hour
RPO (Recovery Point Objective): 1 day

If backend goes down:
1. Users notified via extension (reconnect dialog)
2. All pending calls failed gracefully
3. Meeting notes cached locally (recovery on reconnect)
3. Restore from latest RDS snapshot (1 hour)
4. Redeploy Docker containers (30 minutes)
5. Resume operations
```

