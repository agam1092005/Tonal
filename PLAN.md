# Tonal MVP - Implementation Plan

## Executive Summary

**Tonal** is a production-grade, real-time cross-language communication platform for Google Meet calls that translates English ↔ Hindi bidirectionally while preserving natural voice tone and applying user-toggleable guardrails.

### MVP Scope
- **Language Pair:** English ↔ Hindi (single pair for MVP)
- **Platform:** Google Meet only
- **Audio Flow:** One-way listen + translate + local preview (v1.1 adds virtual mic injection)
- **Guardrails:** User-toggleable settings for sensitive data holds, register/tone control, and profanity sanitization
- **Post-Call:** Structured meeting notes (transcript + decisions + follow-ups) with approval-gated Notion sync

### Key Decisions (Incorporated Feedback)
1. **WebSocket Server:** Uvicorn ASGI + Django Channels + Redis (not Gunicorn WSGI)
2. **TTS Strategy:** Google Cloud TTS for MVP (latency/reliability), Coqui XTTS v2 on GPU as future upgrade
3. **Real-Time Audio Path:** Synchronous async streaming loop (no Celery for live pipeline)
4. **Auth:** JWTAuthentication (consistent, not mixed token types)
5. **Profanity Detection:** Multilingual lexicon + lightweight LLM rewrite (not TextRank)
6. **Audio Output:** v1 = local preview only; v1.1 adds virtual microphone (BlackHole/VB-Cable)
7. **Evaluation:** Dedicated benchmarking task with 50+ test cases before integration testing
8. **Deployment Strategy:** Zero-downtime **Blue-Green deployment in Docker** (`backend-blue` / `backend-green` behind Nginx) with health-check gating (`/api/health/` verifying DB + Redis), one-off backward-compatible migrations, and instant `--rollback` support

---

## Problem Statement

**Pain Point:**
Global client, sales, and support calls face language barriers. Generic live translators fail to:
- Preserve natural voice tone and intent (sounds robotic or loses cultural nuance)
- Prevent sensitive data leakage (numbers, prices, dates spoken aloud untranslated)
- Balance translation formality (Hindi keigo vs. casual phrasing)
- Sanitize hostile/abusive phrasing while preserving core message
- Generate actionable meeting records without manual note-taking

**Solution:**
Tonal eliminates barriers with:
- Real-time bidirectional translation in speaker's natural voice (via speaker embeddings)
- Policy-driven guardrail engine with human-in-the-loop approval
- Structured, approval-gated meeting notes synced to Notion
- Production-hardened backend with observability and cost optimization

---

## User Flow (MVP)

1. **Setup Phase:**
   - User installs Chrome extension
   - User logs in (Google OAuth or email/password)
   - User records 30–60 second voice sample → system extracts speaker embedding → stored in DB

2. **Call Phase:**
   - User joins Google Meet
   - Extension popup: select language pair (English/Hindi), toggle guardrails (sensitive data, register, profanity)
   - Click "Start Tonal" → captures meeting audio via `chrome.tabCapture`
   - Backend transcribes audio (ASR) → translates → applies guardrails → synthesizes TTS
   - User hears translated audio locally in extension (preview mode)
   - Other participants see user speaking normally (no audio injection yet in v1)

3. **Post-Call Phase:**
   - Call ends → backend generates meeting note draft (transcript + key decisions + follow-ups)
   - Extension shows approval popup with note + guardrail audit trail
   - User reviews, edits, approves
   - One-click sync to Notion → structured database entry created with PII masking

4. **Future (v1.1):**
   - Virtual microphone integration (BlackHole/VB-Cable) injects synthesized audio back into Meet
   - Enables true two-way translation (other participants hear translated voice)

---

## Success Criteria

### Functional
- [ ] Extension captures audio from Google Meet without crashing
- [ ] Real-time transcription (1–2 second lag acceptable for MVP)
- [ ] Translation accuracy ≥85% BLEU score (English ↔ Hindi)
- [ ] Voice cloning produces recognizable speaker embeddings (qualitative: "sounds like the speaker")
- [ ] All guardrail types toggle independently and work correctly
- [ ] Sensitive data holds pause TTS and await human approval
- [ ] Meeting notes extracted correctly (≥80% accuracy on decisions/follow-ups)
- [ ] Notion sync preserves structure and applies PII masking

### Non-Functional
- [ ] End-to-end latency: <2 seconds (transcription → translation → TTS output) for MVP
- [ ] No memory leaks on 30+ minute calls
- [ ] Zero unhandled exceptions in live audio path
- [ ] All sensitive data encrypted in transit (TLS) and at rest (DB encryption)
- [ ] Cost per call: <$0.10 (staying within AWS free tier + TTS API budget)

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                     Google Meet Call                             │
└──────────────────────────┬──────────────────────────────────────┘
                           │
                    Chrome.tabCapture
                           │
┌──────────────────────────▼──────────────────────────────────────┐
│                   Chrome Extension (v1)                          │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │ • Audio chunking (16-bit PCM, 16kHz)                   │    │
│  │ • WebSocket client streaming                            │    │
│  │ • Guardrail settings UI (toggles)                       │    │
│  │ • Local preview playback (TTS output)                   │    │
│  │ • Post-call note approval UI                           │    │
│  └─────────────────────────────────────────────────────────┘    │
└──────────────────────────┬──────────────────────────────────────┘
                           │
                    WebSocket (TLS)
                           │
┌──────────────────────────▼──────────────────────────────────────┐
│              Django Backend (ASGI - Uvicorn)                     │
│  ┌────────────────────────────────────────────────────────┐     │
│  │ Real-Time Audio Pipeline (Synchronous Streaming)       │     │
│  │  ASR (AWS Transcribe) → Translate (AWS Translate)      │     │
│  │  → Guardrails (Lexicon + LLM) → TTS (Google Cloud)    │     │
│  │  Latency target: <2s per turn                          │     │
│  └────────────────────────────────────────────────────────┘     │
│                                                                   │
│  ┌────────────────────────────────────────────────────────┐     │
│  │ Post-Call Jobs (Celery - Async)                        │     │
│  │  • Voice embedding extraction                          │     │
│  │  • Meeting note generation (heuristic extraction)      │     │
│  │  • Notion sync (after user approval)                   │     │
│  └────────────────────────────────────────────────────────┘     │
│                                                                   │
│  ┌────────────────────────────────────────────────────────┐     │
│  │ Supporting Services                                     │     │
│  │  • JWT Auth (JWTAuthentication via djangorestframework)│     │
│  │  • PostgreSQL (users, calls, settings, embeddings)     │     │
│  │  • Redis (Django Channels layer, caching)              │     │
│  │  • Structured logging (JSON-formatted)                 │     │
│  └────────────────────────────────────────────────────────┘     │
└──────────────────────────┬──────────────────────────────────────┘
                           │
        ┌──────────────────┼──────────────────┐
        │                  │                  │
        ▼                  ▼                  ▼
    AWS Services      Notion API        Monitoring
   • Transcribe     • Database Entry    • CloudWatch
   • Translate      • PII Masking       • Logs
   • TTS (Google)   • Sync              • Metrics
```

---

## Technology Stack

### Frontend
- **Language:** TypeScript
- **Framework:** React
- **Build:** Webpack (Manifest V3)
- **APIs:** REST + WebSocket
- **Audio:** Web Audio API, `chrome.tabCapture`

### Backend
- **Runtime:** Python 3.11+
- **Framework:** Django 4.2 + Django REST Framework
- **ASGI Server:** Uvicorn + Django Channels (WebSocket support)
- **Task Queue:** Celery + Redis (post-call jobs only)
- **Database:** PostgreSQL 14+
- **Caching:** Redis

### Infrastructure
- **Hosting:** AWS (EC2/ECS or Lightsail)
- **Database:** AWS RDS (PostgreSQL free tier)
- **Storage:** AWS S3 (voice samples, call recordings)
- **Containerization:** Docker + GitHub Actions CI/CD
- **Service Management:** Systemd or Docker Compose

### External APIs
- **Translation:** AWS Translate (free tier: 2M chars/month)
- **Speech-to-Text:** AWS Transcribe (free tier: 250 min/month)
- **Text-to-Speech:** Google Cloud TTS (free tier: 1M chars/month)
- **Notion API:** For meeting note sync
- **Authentication:** Google OAuth (optional for future)

### Open-Source Models
- **TTS (Future):** Coqui XTTS v2 (speaker embedding support)
- **Translation (Fallback):** Helsinki-NLP OPUS MT (en-hi)
- **Speaker Encoder:** Coqui speaker encoder (for embedding extraction)

---

## Revised Task Breakdown (16 Tasks)

### Phase 1: Foundation (Tasks 1–3)
- Task 1: Django Backend + ASGI + Redis
- Task 2: Docker & CI/CD
- Task 3: User Auth & Profile Management

### Phase 2: Core Services (Tasks 4–6)
- Task 4: Translation Service Integration
- Task 5: Guardrail Engine (Multilingual Lexicon + LLM)
- Task 6: TTS + Speaker Embedding Integration

### Phase 3: Extension & Real-Time (Tasks 7–9)
- Task 7: Chrome Extension Core (Audio Capture, WebSocket)
- Task 8: ASR (Speech-to-Text Streaming)
- Task 9: Real-Time Pipeline (ASR → Translate → Guardrails → TTS)

### Phase 4: Post-Call & Notes (Tasks 10–13)
- Task 10: Call Session & Meeting Notes Generation
- Task 11: Meeting Notes UI & Approval Gate
- Task 12: Notion Integration
- Task 13: Observability & Logging

### Phase 5: Quality & Deployment (Tasks 14–16)
- Task 14: Evaluation & Benchmarking (50+ test cases)
- Task 15: Integration Testing & Performance Optimization
- Task 16: Deploy Backend to AWS & Production Hardening

---

## Key Decisions & Trade-offs

| Decision | Rationale | Trade-off |
|----------|-----------|-----------|
| **ASGI (Uvicorn) over WSGI** | WebSocket support for real-time streaming | Requires additional infrastructure (Redis, channel layer) |
| **Google Cloud TTS for MVP** | Low latency, managed service, stays within free tier | Loss of voice cloning initially; Coqui XTTS v2 upgrade path in v1.1 |
| **Synchronous live pipeline** | Avoids Celery broker overhead in hot path; <2s latency achievable | Requires careful async/await structuring; scaling to 100+ concurrent users needs load balancing |
| **Lexicon + LLM for profanity** | Multilingual, context-aware, preserves core message | LLM API calls add cost; fallback needed if API fails |
| **Local preview (v1) only** | Fast MVP delivery; no virtual mic complexity | Users can't hear real two-way translation yet; v1.1 adds virtual mic |
| **Notion sync post-call** | Approval gate prevents accidental leaks; async task avoids blocking call | Requires user to approve manually; more steps for user |

---

## Risk Mitigation

| Risk | Impact | Mitigation |
|------|--------|------------|
| **Audio latency exceeds 2s** | Poor user experience, unusable product | Benchmark early (Task 14); profile all stages; use timeouts and fast fallbacks |
| **TTS quality poor with speaker embeddings** | Voice doesn't sound natural | A/B test speaker embedding vs. pre-recorded voices; fallback to standard Google TTS voice |
| **Guardrail false positives (hold too much)** | Frustration, unusable; hold nothing (false negatives) | Build 50+ case test set; use precision/recall metrics; user toggle to disable overly strict rules |
| **ASR misrecognizes code-mixed text** | Garbage in → garbage out | Pre-process Hindi/Hinglish with language detection; include code-mixed test cases |
| **Cost overruns** | Unsustainable free-tier usage | Monitor API calls hourly; set hard rate limits; use free-tier models as fallback |
| **Notion sync fails silently** | Data loss, audit trail broken | Retry logic (exponential backoff); store failed syncs in DB; alert user on failure |
| **Extension crashes during long call** | Call unusable, data lost | Implement auto-recovery; session persistence; test 60+ minute calls |

---

## Success Metrics (Post-MVP)

- **Call Completion Rate:** ≥95% (no crashes, hangs, or dropouts)
- **Translation Quality:** BLEU ≥85%, user satisfaction ≥4/5
- **Guardrail Accuracy:** Sensitive data catch rate ≥95%, false positive rate <5%
- **Latency P50:** <1.5s, P99: <3s
- **Cost per Call:** <$0.05 (target), <$0.10 (acceptable)
- **Meeting Notes Quality:** Key decision extraction ≥80%, follow-up accuracy ≥75%
- **User Retention:** ≥60% 7-day retention for real users (future metrics)

---

## Timeline Estimate

| Phase | Tasks | Duration | Blockers |
|-------|-------|----------|----------|
| Foundation | 1–3 | 1 week | Django setup, auth framework |
| Core Services | 4–6 | 2 weeks | TTS latency testing, translation API setup |
| Extension & Real-Time | 7–9 | 2 weeks | Chrome API learning, WebSocket streaming |
| Post-Call & Notes | 10–13 | 1.5 weeks | NLP for decision extraction, Notion API integration |
| Quality & Deployment | 14–16 | 1.5 weeks | Benchmarking data collection, AWS setup |
| **Total (MVP)** | **1–16** | **~8 weeks** | Parallel work possible in phases 2–4 |

---

## Next Steps

1. Review and approve this plan
2. Create detailed task files (see `TASKS.md`)
3. Set up GitHub repo and CI/CD pipeline
4. Begin Phase 1 (Foundation) with Task 1

---

## Appendix: Terminology

- **ASR:** Automatic Speech Recognition (speech-to-text)
- **TTS:** Text-to-Speech (text-to-audio)
- **ASGI:** Asynchronous Server Gateway Interface (WebSocket-capable)
- **WSGI:** Web Server Gateway Interface (HTTP only, synchronous)
- **Guardrails:** Policy-driven filters to prevent harmful/leaky translations
- **Speaker Embedding:** Vector representation of a person's voice characteristics
- **BLEU:** Bilingual Evaluation Understudy (translation quality metric, 0–100)
- **PII:** Personally Identifiable Information (phone numbers, emails, addresses)
- **Latency:** Round-trip time from input to output
- **Throughput:** Calls/users processed per unit time
