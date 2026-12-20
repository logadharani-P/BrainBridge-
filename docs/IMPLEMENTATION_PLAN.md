# BrainBridge — Implementation Plan

Delivered in verifiable phases. A phase is only "done" when its code runs and its checks pass.

## Phase 0 — Inspect and plan

- [x] Verify workspace path and contents
- [x] Record tool versions
- [x] Create plan, architecture, and status documents
- [x] Create root README

## Phase 1 — Foundation (done)

Goal: a runnable, authenticated, persisted application shell with no fabricated data.

**Backend**
- [x] FastAPI application factory, versioned `/api/v1` router
- [x] Settings via pydantic-settings, `.env.example`
- [x] SQLAlchemy 2.0 models: `profiles`, `student_interests`
- [x] Alembic configuration + initial migration
- [x] Supabase JWT verification (HS256 secret **and** JWKS asymmetric keys)
- [x] `GET /health` with a real database probe
- [x] Profile read / update / onboarding-completion endpoints
- [x] Interests replacement endpoint
- [x] Dashboard metrics derived only from real rows
- [x] Centralised error handling, request-id logging, in-process rate limiting
- [x] Pytest suite: auth, validation, isolation, profile lifecycle
- [x] AI provider abstraction + official `google-genai` Gemini provider (Phase 2.1)
- [x] AI configuration validation, typed error mapping, `GET /api/v1/ai/status`
- [x] AI unit tests with injected fake SDK client (no API key or network needed)

**Frontend**
- [x] Vite + React 18 + TypeScript strict
- [x] Tailwind design tokens for light/dark, Inter font
- [x] Supabase auth context (session persistence, password reset)
- [x] Protected routes + onboarding gate
- [x] Registration, login, forgot password, reset password screens
- [x] Multi-step onboarding wizard
- [x] Responsive app shell: sidebar (collapsible), top bar, mobile drawer
- [x] Dashboard built from the real profile with explicit empty states
- [x] Profile editing, settings, theme switch
- [x] Typed API client, TanStack Query, toast system, error boundary
- [x] Vitest + React Testing Library suite

**Deferred to later phases (honest placeholders only)**
- AI Assistant, Study Materials, Books, Videos, Assessments, Gamification, Progress

## Phase 2 — AI assistant and study materials

### Phase 2.1 — AI provider architecture with Google Gemini (done)
- [x] `AIProvider` abstraction: `generate()` and `generate_structured()`
- [x] `GeminiProvider` using the official `google-genai` SDK, server-side key only
- [x] Structured request/response schemas (`AIRequest`, `AIResponse`, `AIStructuredResponse[T]`)
- [x] Timeout, rate limit, auth, outage and malformed-output mapping to safe app errors
- [x] Configuration validation + `GET /api/v1/ai/status` + `ai_configured` in `/health`
- [x] Unit tests with mocked provider responses (no API key required)

### Phase 2.2 — AI Assistant and conversation persistence (done)
**Backend**
- [x] `conversations` / `messages` models + Alembic migration `0002_assistant`
  (profile FK cascade, language/role checks, unique position, indexes) + Supabase RLS SQL
- [x] Profile- and language-aware system prompt (English / Tamil), bounded recent history
- [x] `AssistantService`: ownership-scoped CRUD, atomic user+assistant persistence only
  after a successful AI reply, auto-title, conflict retry
- [x] Authenticated endpoints under `/api/v1/assistant` (create/list/get/patch/delete
  conversations, send message), per-student message rate limit
- [x] Tests: auth, validation, cross-student isolation, persistence/ordering, context
  limits, language switching, provider failure/timeout with no partial writes, rate limit

**Frontend**
- [x] Typed assistant API client + TanStack Query hooks + AI status
- [x] Polished AI Assistant page: conversation sidebar (new chat, rename, two-step delete),
  responsive mobile history drawer, English/Tamil selector, message bubbles with safe light
  Markdown, starter prompts, sending/typing states, error + Retry / Edit message, and a
  configuration banner that disables sending when AI is not configured
- [x] Component tests (real-API-only behaviour: no hardcoded assistant replies)

### Phase 2.3+ — Documents and RAG (not started)
- [ ] Private document upload → Supabase Storage, PyMuPDF / python-pptx extraction
- [ ] Chunking + embeddings (pgvector) + RAG Q&A with page/slide citations in conversations
- [ ] Summaries, key concepts, definitions, formulas, flashcards, practice questions
- [ ] Streaming assistant replies and retry/backoff for upstream 429s

## Phase 3 — Books and videos

- Google Books / Open Library discovery (server-side proxy)
- YouTube Data API v3 search, quota-aware error surfacing
- Saved books, saved videos, watch history

## Phase 4 — Assessments, personalisation, gamification

- Gemini-generated assessments with strict schema validation
- Attempt persistence, scoring, topic performance
- Rule-based recommendation engine with per-item explanations
- XP ledger, streaks, achievements — all derived from recorded events

## Phase 5 — Hardening

- Security review: authorization on every resource, RLS verification
- Accessibility and responsive review
- Full test pass, production builds, deployment documentation

## Engineering rules applied throughout

1. No fabricated runtime data. Empty database → empty state, never sample rows.
2. No hardcoded AI output. Missing credentials → configuration error.
3. Business logic in services, not route handlers.
4. Every student-owned row is scoped by the authenticated user id.
5. Migrations for every schema change.
6. Tests assert failure paths as well as success paths.
