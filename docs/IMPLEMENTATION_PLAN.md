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

### Phase 2.3 — Documents, embeddings and RAG (done)

**Backend**
- [x] `documents`, `document_chunks` (pgvector on PostgreSQL, JSON fallback on SQLite),
  `document_summaries`, `flashcards`, `practice_questions` models +
  Alembic migration `0003_documents` + `supabase/migrations/0003_documents_rls.sql`
- [x] Private document storage abstraction: Supabase Storage via service-role key
  (`<user>/<document_id>.<ext>` paths, private bucket) with local dev/test fallback;
  production refuses unconfigured storage; safe cascading delete
- [x] Upload validation (extension, MIME, file signature, configurable size limit,
  duplicate handling); honest rejection of legacy `.ppt`, corrupt/encrypted PDFs and
  image-only PDFs (no OCR)
- [x] PDF extraction (PyMuPDF) and PPTX extraction (python-pptx) preserving page/slide
  numbers and section headings
- [x] Sentence/paragraph-aware configurable chunking with overlap and page/slide boundary
  metadata
- [x] `EmbeddingProvider` abstraction + official `google-genai` Gemini embeddings
  (`gemini-embedding-001`, configurable dimension, batched, validated finite vectors)
- [x] Background processing pipeline with explicit statuses
  (`uploaded → queued → extracting → chunking → embedding → ready/failed`), idempotent
  retries, no duplicate chunks, `ready` only after all stages succeed
- [x] Owner-scoped similarity retrieval (pgvector `<=>` SQL on PostgreSQL, cosine similarity
  on SQLite) with configurable top-K, threshold and context budget
- [x] Grounded Q&A + Assistant integration: document multi-select persisted per
  conversation, follow-up context, verified `[Document name, Page N]` /
  `[Presentation name, Slide N]` citations, source metadata, honest 409/422/503 errors
- [x] Saved, cached, regenerable summaries (`short`, `detailed`, `section`, `key_points`,
  `definitions`, `revision_notes`) in English/Tamil with structured Pydantic validation,
  map-reduce / hierarchical condensing for long documents, honest size-limit failure
- [x] Grounded flashcards (dedupe, list/get/delete) and practice questions
  (MCQ/short-answer/conceptual/revision, answers hidden until submit, auto-grading for
  MCQs, model answers for open-ended questions, dedupe)
- [x] Tests: extraction/chunking/embeddings/storage, RAG/QA/Assistant grounding, summaries,
  flashcards, practice grading, cross-user isolation and rate limits

**Frontend**
- [x] Typed API client + hooks for documents, processing status polling, content preview,
  summaries, flashcards and practice questions
- [x] Polished responsive **My Study Materials** workspace: drag-and-drop/file-picker upload
  with file info + real progress, document list with type/status badges, retry, two-step
  delete, empty/loading/error states, status filter, pagination
- [x] Document workspace with tabs: Summary (short/detailed/section), Key Points,
  Definitions, Revision Notes (copy, regenerate, delete), Flashcards (study mode with
  reveal/prev/next/progress), Practice Questions (quiz with submit, progress, real score,
  explanations after submit), Content Preview
- [x] Assistant composer document picker (single/multiple ready documents), grounding kept
  across follow-ups, source chips on cited replies, open cited source in the workspace
- [x] Frontend tests for the workspace and Assistant grounding

**Not in 2.3 (future)**
- Streaming assistant replies and retry/backoff for upstream 429s
- OCR for scanned/image-only PDFs
- Live verification against Gemini, Supabase Storage and PostgreSQL/pgvector (requires
  credentials; not available in this workspace)

## Phase 3 — Books and videos

### Phase 3.1 — Discovery, saved resources, history and personalization backend (done)
- [x] `BookProvider` (`GoogleBooksProvider` with optional `GOOGLE_BOOKS_API_KEY`,
  `OpenLibraryProvider` with no key) and `VideoProvider` (`YouTubeProvider`, official
  YouTube Data API v3 only, required `YOUTUBE_API_KEY`) behind a shared service layer
- [x] Book search/detail by title, author, subject or keyword with pagination, cover
  URLs, author/publisher/publication-date/description/ISBN/subjects when reported, honest
  `null`/`[]` for missing metadata and provider attribution
- [x] Video search/detail with metadata, channel, thumbnail, published date, available
  duration, canonical video URL, token pagination and attribution; no scraping
- [x] `saved_books`, `saved_videos`, `resource_history` models with owner FKs, unique
  per-student save constraints, check constraints, indexes, timestamps; Alembic migration
  `0004_resources` and Supabase RLS SQL `0004_resources_rls.sql`
- [x] Authenticated, validated, rate-limited endpoints for book/video search and detail,
  save/unsave books and videos, combined saved list, explicit/automatic history and
  recommendations (mounted under `/api/v1/resources` and unprefixed `/resources`)
- [x] Authoritative provider metadata snapshots on save; duplicate save rejection;
  missing-metadata preservation; failed provider calls store nothing and write no history
- [x] Transparent rule-based recommendations using only real profile interests/programme
  and resource metadata, with `basis`, `interests`, `score`, `matched_interests`,
  `matched_terms` and `reason`; no fabricated history/preferences
- [x] Safe provider error mapping (`youtube_not_configured`, authentication, quota/rate
  limit, timeout, unavailable, invalid response, not found, duplicate saved resource)
  with keys and raw upstream payloads never exposed
- [x] Tests with mocked HTTP transports (`httpx.MockTransport`): provider parsing,
  pagination, missing metadata, invalid responses, HTTP/transport error mapping, auth,
  ownership isolation, duplicate saves, history, recommendations, validation and rate
  limits
- [x] Updated `README.md`, `docs/ARCHITECTURE.md`, `docs/BUILD_STATUS.md` and this plan,
  including `GOOGLE_BOOKS_API_KEY`/`YOUTUBE_API_KEY` setup and quota notes

### Phase 3.2 — Books/Videos/Saved/History frontend (done)
- [x] `/books` Discover Books page: search form + guarded debounced auto-search, Google
  Books/Open Library provider filter, offset pagination with load-more, duplicate
  de-duplication, honest loading/empty/error/end states, provider attribution and safe
  links only when supplied
- [x] `/videos` Learn Through Videos page: search, token pagination with repeated-token
  guard, duration/date/channel formatting, "Open on YouTube" only for real safe URLs,
  honest missing-metadata labels
- [x] Book/video cards and accessible details dialogs (full metadata, focus trap,
  Escape close, focus restore, retryable provider errors, save/unsave action)
- [x] Backend-persisted saved library (`/saved` tabs, pagination, unsave removal) and
  Resource History (`/history` resource-type tabs, action filter, cleared-filter empty
  state, detail views for valid resources); no `localStorage` source of truth
- [x] Typed API client resource methods/types, React Query hooks (user-scoped keys,
  capped retry, cache invalidation on save/unsave and recorded view), accessible tabs and
  pagination components; routes/navigation and Dashboard card updated
- [x] Frontend tests for Books, Videos, Saved, History, nested routes/auth expiry, focus
  and keyboard dialog behaviour, pagination/repeated-token guard, save/unsave calls,
  recommendations/basis/reasons and error/empty/loading states

### Phase 3.3 — Activity-aware explainable personalization (done)
- [x] Extended the transparent rule-based recommendation engine with bounded real
  signals from saved books/videos, distinct search queries and viewed resources
  (viewed metadata fetched from the same providers; failures drop that signal safely)
- [x] Preserved the original interest/programme weights and response fields; added
  bounded per-source weights/caps, recurring-topic bonus from ≥2 distinct sources,
  previously-viewed penalty, saved-candidate exclusion and top-N diversity penalty
- [x] Excluded/no-double-count logic, owner-scoped loading only, no inferred mastery or
  sensitive traits; additive `activity` response plus `matched_activity`,
  `score_breakdown`, `previously_viewed` and honest reasons/basis labels
- [x] Backend tests for activity ranking, fallback with insufficient activity, saved/
  viewed/searched signals, explanations, empty history, student isolation, invalid
  responses, provider failure handling and rate limits
- [x] Updated `README.md`, `docs/ARCHITECTURE.md`, `docs/BUILD_STATUS.md` and this plan

**Not yet done (honest gaps)**
- [x] Live verification against YouTube Data API v3, Open Library and Google Books →
  Open Library fallback (search, detail, save, saved list, history, recommendations);
  direct Google Books remains upstream-blocked (403 permission failure with the
  configured key, 429 quota exhaustion without it).
- [ ] Live PostgreSQL/RLS execution, Supabase Storage and real-browser E2E (tests use
  mocked HTTP transports and a mocked frontend API client).
- [x] Bounded provider response caching, upstream 429/quota cooldown and bounded
  retry/backoff for transient failures.
- [ ] Open Library exact pagination and embedding-based/semantic recommendation signals
  beyond the transparent metadata/activity rules

## Phase 4 — Assessments and gamification (done)

**Backend**
- [x] `assessments`, `assessment_questions`, `assessment_attempts`, `attempt_answers`,
      `achievement_definitions`, `student_achievements`, `xp_transactions`,
      `learning_activities`, `study_plans`, `study_plan_items` models + Alembic migration
      `0005_assessments_gamification` + Supabase RLS `0005_assessments_gamification_rls.sql`
- [x] Gemini-generated assessments through the existing `AIProvider.generate_structured`
      abstraction: selected topics, programme, difficulty, question count, optional
      question types, optional study material, `en`/`ta`, and document-grounded generation
      from stored ready-document excerpts with validated source references
- [x] Strict Pydantic AI output schemas (`extra="forbid"`, bounded counts/strings/options)
      and post-validation of question count, type subset, distinct prompts, options/answer
      matches and document references; AI failures map to existing safe errors and store
      nothing
- [x] Question types `mcq`, `multiple_select`, `true_false` (deterministic grading) and
      `short_answer` (normalized exact match, then structured semantic AI evaluation;
      low-confidence/uncertain/invalid/unavailable → `needs_review` with no invented score)
- [x] Attempt start/resume, ownership-scoped take payloads with no answer leakage,
      server-side answer validation and grading, atomic conditional-claim submission,
      completion time, topic performance, idempotent retries, rollback on failure
- [x] Centralized gamification rules (`rules.py`): XP (+20 completion, +5 correct answer,
      +20 perfect-score bonus), 12 level thresholds/titles, UTC-day streak calculation,
      achievement catalogue with server-confirmed conditions and unique awards, append-only
      idempotent XP ledger, verified learning-activity history
- [x] Results/review endpoint with real score/counts/time/rewards/level-up/new
      achievements/answers/explanations/sources and optional grounded mistake explanation
      for incorrect answers
- [x] Per-student rate limits, validation (`422`), safe domain errors (`404`/`409`/`422`),
      cross-student isolation and no client-writable XP/badges/grades
- [x] Backend tests (`test_assessments.py` 25, `test_gamification.py` 11): generation,
      validation, AI-unavailable, grading paths, provisional score, persistence,
      idempotency/duplicates, ownership, rollback, history, XP ledger/levels, streaks and
      UTC day handling, achievements

**Frontend**
- [x] Typed API client, TanStack Query hooks, labels/formatters/error helpers and test
      fixtures for assessments, gamification and personalization
- [x] `/assessments` dashboard: stats, in-progress resume, creation form (validation,
      `?topic=` prefill, unavailable-AI state), available assessments, topic performance
      bars gated on ≥3 graded answers, history panel with filters/pagination
- [x] `/assessments/:assessmentId` taking flow: overview/start, accessible question
      navigator and progress, inputs for all question types, draft persistence and
      restoration, before-unload guard, previous/next, submit confirmation dialog with
      focus/Escape handling, inline errors, submitted-attempt redirect
- [x] `/assessments/:assessmentId/results/:attemptId`: provisional/final score, counts,
      time, rewards/level-ups/new achievements, topic bars, full answer review with
      sources/grading method, "Explain my mistake" for incorrect answers only
- [x] `/gamification`: XP/level/progress, current/best streaks and active-today, earned vs
      locked badges with real progress, XP rules, paginated XP ledger and activity history,
      honest new-user empty states
- [x] Frontend tests for all assessment/gamification pages, interactions, errors, empty
      states and route integration (mock API client; no fabricated runtime data)

## Phase 5 — Personalized learning intelligence and hardening (done)

**Backend**
- [x] Deterministic learning intelligence derived only from persisted real data:
      overall performance, graded-topic classification (≥3 graded answers), strengths,
      focus topics, repeated mistakes, weak question types, score trend, insufficient-data
      notes and evidence-based recommendations with real action routes
- [x] No fabricated history, no mastery inference from resource opens, no permanent-weakness
      labels from a single low score, no sensitive inferences
- [x] Lightweight deterministic weekly study plan (UTC Monday–Sunday): topics, activities,
      priorities, targets/reasons, existing plan reused within the week; supported
      assessment tasks auto-verified only by post-plan submitted evidence; unsupported or
      unverified completion rejected with safe 409 errors
- [x] Dashboard API extended with additive `gamification` and `insights` derived from real
      records (null for learners without data)
- [x] Backend tests (`test_personalization.py` 19): insights thresholds, insufficient data,
      repeated mistakes, trends, recommendations, weekly plan generation/regeneration,
      verified completion, pre-plan attempts, unsupported tasks, ownership, isolation
- [x] Documentation updated: `README.md`, `docs/ARCHITECTURE.md`,
      `docs/BUILD_STATUS.md`, `docs/IMPLEMENTATION_PLAN.md`

**Frontend**
- [x] `/study-plan`: plan load/generate/error states, progress and tasks with reasons,
      priorities and targets, "Verify & mark complete" only for supported tasks,
      suggestion-only informational tasks, insights and recommendation cards with evidence
      and links
- [x] Dashboard and Progress pages consume real gamification/insights data with honest
      empty and degraded states, real performance metrics, recent attempts (resume/view
      results), strengths, topics to revisit and suggested next activity
- [x] Routes/navigation updated (`/assessments`, assessment take/results, `/gamification`,
      `/study-plan`) inside the protected layout; stale planned placeholders removed
- [x] Frontend tests for StudyPlan, Dashboard, Progress, routes and auth redirects;
      full typecheck, test suite and production build pass

**Not yet done (honest gaps)**
- [ ] Live verification against Gemini (assessment generation, semantic short-answer
      grading, mistake explanations), Supabase Auth/PostgreSQL and RLS SQL `0005`
      (no credentials/project exist in this workspace; tests use fake AI providers and a
      mocked frontend API client; migrations ran on SQLite only)
- [ ] Real-device responsive/screen-reader audit and real-user quality review of AI grading
      and study-plan usefulness
- [ ] Production hardening not in scope: provider caching/backoff, streaming replies, OCR,
      external worker queue, Redis-backed rate limiting, frontend route code splitting

## Phase 6 — Integration, security and deployment-readiness review (code/local checks done)

- [x] Repository-wide audit of Phase 1–5 backend/frontend integration, auth/profiles,
      assistant, documents/RAG, resources, assessments, gamification, personalization,
      database constraints/RLS, security, performance, accessibility and deployment
      readiness; no features rebuilt and no tests removed.
- [x] JWT issuer validation (`SUPABASE_JWT_ISSUER` or derived from `SUPABASE_URL`),
      credentials-free CORS, absolute request-size cap (including chunked bodies),
      bounded rate-limiter pruning, production API-docs hiding (`PUBLIC_API_DOCS`).
- [x] Document processing re-verifies stored object path against owner + document id
      before download; tampered paths fail safely without reading foreign objects.
- [x] RLS hardening: `0001`–`0005` SQL updated to owner-scoped **read-only** client
      policies with backend-only writes; old owner-write policy names dropped;
      `achievement_definitions` remains authenticated read-only; private Storage bucket
      is owner-folder read-only.
- [x] Frontend route-level lazy loading + Suspense and Vite vendor chunk splitting;
      main JS reduced from ~983 kB to ~144 kB and >500 kB warning eliminated.
- [x] Accessibility: shared focus trap for mobile nav/assistant drawer/assessment submit
      confirmation/document delete confirmation; Framer Motion respects reduced-motion.
- [x] Localization scope documented honestly: UI is English-only; `en`/`ta` controls
      AI-generated content only; post-release i18n plan added.
- [x] Preview deployment configs (`render.yaml`, `frontend/vercel.json`,
      `frontend/netlify.toml`) and docs (`docs/DEPLOYMENT.md`,
      `docs/PRODUCTION_READINESS.md`, `docs/PHASE6_RELEASE_SUMMARY.md`) added; no
      deployment performed.
- [x] Regression tests added for JWT issuer, CORS, oversized/chunked requests,
      production docs hiding and tampered storage path; backend `672 passed`, `pip check`
      clean, SQLite Alembic chain `upgrade head -> check -> downgrade base`, offline
      PostgreSQL DDL generation, frontend typecheck, `151 passed / 21 files`, production
      build succeeds.
- [x] Live Gemini (`gemini-3.5-flash-lite` + `gemini-embedding-001`) and live
      YouTube/Open Library/Google Books-fallback verification with real credentials using
      a disposable in-memory SQLite database; `render.yaml`, backend default and docs
      aligned to the tested Gemini model; Supabase auth JWKS/settings reachable.
- [ ] External verification still open: live PostgreSQL/Supabase migration + two-user RLS
      execution, live Supabase Storage/Auth session flows, human-reviewed
      grading-quality sample, real-browser authenticated E2E/responsive/a11y pass, and
      actual hosting deployment.

## Engineering rules applied throughout

1. No fabricated runtime data. Empty database → empty state, never sample rows.
2. No hardcoded AI output. Missing credentials → configuration error.
3. Business logic in services, not route handlers.
4. Every student-owned row is scoped by the authenticated user id.
5. Migrations for every schema change.
6. Tests assert failure paths as well as success paths.
