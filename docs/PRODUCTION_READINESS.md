# BrainBridge Production-Readiness Checklist

Status: **Production configuration prepared — deployment, Supabase PostgreSQL/RLS/Storage and browser E2E pending**

Last reviewed: 2026-12-22

Legend: `[x]` verified in this workspace by code review and automated tests;
`[ ]` requires live credentials, PostgreSQL/Supabase, real AI calls, or manual browser
testing and remains unverified.

## 1. Code and test gates

- [x] Backend full test suite runs cleanly with fake AI/providers and SQLite.
- [x] `pip check` reports no dependency conflicts.
- [x] Alembic chain `upgrade head -> alembic check -> downgrade base` reaches
  `0005_assessments_gamification` on an isolated SQLite database.
- [x] Frontend `npm run typecheck`, full Vitest suite and production build pass.
- [x] Route-level lazy loading and vendor chunk splitting remove Vite's >500 kB
  chunk-size warning.
- [x] `.env` files are ignored; only `.env.example` placeholders are tracked; no DB,
  storage, build output or dependency directories are tracked.
- [x] Secrets scan found no real keys in tracked files.

## 2. Backend security and integration

- [x] JWT signature, `exp`, `aud` and configured/derived `iss` are verified; missing
  auth config fails closed.
- [x] Backend routes derive identity only from verified tokens and scope reads/writes by
  profile ownership; foreign IDs return 404.
- [x] Error envelope is consistent and non-leaking; unexpected errors return generic 500
  with a request id.
- [x] CORS uses explicit origins, no browser credentials, and a bounded header/method set.
- [x] Absolute request-body cap (including chunked bodies) returns safe `413`; upload
  validation enforces per-file type/size/content limits.
- [x] Storage paths are server-generated and re-verified against profile/document id
  before processing downloads.
- [x] In-process rate limiter prunes stale buckets and is documented as single-instance
  only.
- [x] Production hides `/docs` and `/openapi.json` unless `PUBLIC_API_DOCS=true`.
- [x] Backend/frontend API contract reviewed: endpoints, methods, query params and
  response types align across phases.
- [ ] Live auth/session-expiry flow against Supabase Auth (requires a real user session).
- [ ] Live Supabase Storage upload/download/delete and private-bucket enforcement.
- [x] Supabase auth endpoints reachable: JWKS (EC key) HTTP 200 and auth settings HTTP 200
  with the frontend publishable key; frontend/backend Supabase project hosts match.
- [x] Live YouTube Data API v3 (search, details, save, recommendations) and Open Library
  (search, details, saved, recommendations) verified with real credentials and shared
  cache/retry/cooldown policy.
- [x] Open Library fallback verified live for Google Books search/save/recommendations with
  honest `fallback_from`/`fallback_reason` metadata; direct Google Books remains blocked
  upstream (403 permission failure with key, 429 quota exhaustion without key).

## 3. Database and Row Level Security

- [x] All Phase 1-5 tables have SQLAlchemy models, Alembic migrations, constraints and
  indexes reviewed; RLS SQL reviewed for all 22 tables.
- [x] RLS hardening: clients are read-only on all Phase 1-5 tables; `achievement_definitions`
  is readable by authenticated users; direct client writes to profiles/interests,
  documents, resources, assistant tables, assessments, attempts, XP, activities, study
  plans and study-plan items are denied.
- [x] Storage policy SQL keeps `study-materials` private and owner-folder read-only, with
  the bucket-name caveat documented.
- [x] SQL migrations include `drop policy if exists` for upgraded projects.
- [x] Offline PostgreSQL DDL generation from `alembic upgrade head --sql` produced all 22
  application tables, 28 indexes, `vector(768)`, JSON columns and `CREATE EXTENSION vector`
  with no SQLite artifacts (execution against Supabase still required).
- [ ] `alembic upgrade head` and `alembic check` on a real PostgreSQL/Supabase database
  (including `vector(768)` extension and constraints/indexes).
- [ ] Separate test database `upgrade -> downgrade -> upgrade` and rollback exercise.
- [ ] RLS execution with at least two authenticated Supabase users for every table:
  user A can select only A's rows; insert/update/delete by client keys is denied;
  user B sees none of A's rows; `achievement_definitions` is readable.
- [ ] Storage RLS with two real users confirms private objects cannot be read across
  owners or publicly.

## 4. Live AI (Gemini) and grading quality

- [x] All AI calls pass through `AIProvider` / `generate_structured`; provider errors map
  to safe codes and no AI response is fabricated when unconfigured.
- [x] Mocked tests cover assistant, structured generation, document grounding,
  summaries, assessment generation, short-answer grading, mistake explanations and
  provider failure/validation paths.
- [x] Live Gemini evaluation using `gemini-3.5-flash-lite` + `gemini-embedding-001`:
  assistant, structured outputs, grounded document answers with citations, summaries,
  flashcards, practice generation/submission, assessment generation/submission/grading
  and mistake explanations.
- [ ] Controlled grading-quality sample (correct, incorrect, alternative wording,
  partial, ambiguous, empty, review-needed) reviewed by a human for consistency and
  threshold behaviour.
- [ ] Live failure-mode check: timeout, 429, invalid JSON/schema, rejected key and
  safety-block responses map to safe errors with no partial writes.

## 5. Frontend, browser and accessibility

- [x] Typed API client, auth-only Supabase usage (no direct browser DB/storage writes),
  user-scoped React Query keys and cache invalidation reviewed.
- [x] Mocked unit/integration tests cover pages, route guards, loading/empty/error/retry
  states, dialogs and key interactions.
- [x] Focus management added for mobile navigation, assistant mobile drawer, assessment
  submission confirmation and document-delete confirmation; Escape closes dialogs and
  focus is restored where applicable.
- [x] Reduced-motion preferences respected by Framer Motion drawers and global CSS;
  light/dark tokens and responsive utility classes reviewed in code.
- [ ] Real browser E2E of the full student journey:
  register -> onboarding -> dashboard -> assistant -> documents -> books/videos ->
  assessment -> results -> gamification -> insights -> study plan -> logout.
- [ ] Responsive checks at mobile/tablet/desktop widths in light and dark themes.
- [ ] Keyboard-only walkthrough, focus-visible checks, dialog screen-reader labels and
  automated accessibility scan (e.g. axe) in a real browser.
- [ ] Screen-reader pass (NVDA/VoiceOver) and browser reduced-motion verification.

## 6. Performance and scalability

- [x] Route-level code splitting and vendor chunks reduce initial JS and remove the
  >500 kB chunk warning.
- [x] React Query caching, bounded retries and query invalidation reviewed.
- [x] Pagination/limit bounds and debounced resource search reviewed.
- [x] Rate limiter memory bounded by stale-bucket pruning.
- [x] Scalability limits documented: single-instance in-process limiter, background
  document processing, non-streaming AI replies, no provider response cache, optional
  pgvector HNSW index.
- [ ] Lighthouse/WebPageTest measurement against a deployed build.
- [ ] Load/soak test and real pgvector retrieval performance with representative data.

## 7. Deployment readiness

- [x] `.env.example` files reviewed; deployment variables documented.
- [x] Preview configs added: `render.yaml`, `frontend/vercel.json`,
  `frontend/netlify.toml` (SPA rewrites + basic headers).
- [x] `docs/DEPLOYMENT.md` documents Supabase setup, migrations, Vercel/Netlify frontend,
  Render/Railway-style backend, post-deploy checks and rollback.
- [x] Escalation path documented for multi-instance rate limiting and background work.
- [x] `render.yaml`, backend default and `.env.example` aligned to tested
  `GEMINI_MODEL=gemini-3.5-flash-lite`; `frontend/vercel.json` provides SPA rewrites and
  security headers.
- [ ] Actual provider deployment, custom domains/TLS, environment variables and
  post-deploy smoke checks.
- [ ] Backup/restore drill and alerting/log retention configuration.

## 8. Localization

- [x] Current scope documented honestly: the **UI is English-only**. `en`/`ta` controls
  the language of AI-generated assistant replies, summaries, flashcards, practice,
  assessments and explanations only. No claim of a bilingual UI is made.
- [ ] Post-release i18n implementation (not started): introduce a typed i18n layer
  (e.g. `react-i18next` with `en` and `ta` resource bundles), replace hardcoded copy
  module by module, add locale-aware date/number formatting (`Intl`), validate Tamil
  text wrapping/fonts and line height, localize validation/error messages from stable
  error codes, and add tests for both locales. This was deliberately deferred to avoid
  destabilizing the release.

## 9. External verification commands

Run these once real credentials are available in an isolated environment:

```powershell
# Backend (from backend/)
.\.venv\Scripts\python.exe -m pytest -q
alembic upgrade head
alembic check
alembic downgrade base
alembic upgrade head

# Supabase SQL editor
# Run 0001 -> 0005 in order, then execute two-user RLS probes per table.
```

Recommended live grading sample set (human-reviewed, stored outside production data):
one exact correct, one incorrect, one correct paraphrase, one partially correct, one
ambiguous, one empty answer, and one case expected to be flagged `needs_review`.
