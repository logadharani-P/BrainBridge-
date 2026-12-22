# BrainBridge — Build Status

_Last updated: 2026-12-22_

## Completed phases

- **Phase 1 — Foundation (complete)**
- **Phase 2.1 — AI Provider Architecture with Google Gemini (complete)**
- **Phase 2.2 — AI Assistant and Conversation Persistence (complete)**
- **Phase 2.3 — Study Documents, Embeddings, RAG and Study Materials (complete)**
- **Phase 3.1 — Books & Educational Video Discovery — Backend foundation (complete)**
- **Phase 3.2 — Books/Videos/Saved/History Frontend Workspace (complete)**
- **Phase 3.3 — Activity-aware Explainable Personalization (complete)**
- **Phase 4 — Real Assessments and Meaningful Gamification (complete)**
- **Phase 5 — Personalized Learning Intelligence and Hardening (complete)**
- **Phase 6 — Integration, Security, Accessibility and Deployment-Readiness Review
  (complete; production configuration prepared, live database/RLS/Storage, browser E2E
  and deployment pending)**

> Historical phase verification notes below are preserved as written at the time. For the
> current production-readiness status and open items, see the Phase 6 section at the end
> and [`docs/PRODUCTION_READINESS.md`](PRODUCTION_READINESS.md).

`/assistant`, `/materials`, `/books`, `/videos`, `/saved`, `/history`,
`/assessments`, `/assessments/:assessmentId`,
`/assessments/:assessmentId/results/:attemptId`, `/gamification` and `/study-plan` are
live. Phase 3.1 adds authenticated backend APIs for book discovery (Google Books + Open
Library), official YouTube Data API v3 video discovery, saved books/videos, interaction
history and transparent rule-based recommendations. Phase 3.2 adds the responsive
frontend workspace consuming those APIs (search, filters, details, save/unsave, saved
library, history and recommendation panels). Phase 3.3 extends recommendation ranking
with bounded real saved/searched/viewed signals while preserving the original
interest/programme scoring. Phase 4 adds AI-generated topic/document-grounded assessments,
an idempotent server-graded attempt flow, results/review with topic performance and
optional grounded mistake explanations, and a verified gamification system (central XP
rules, levels, UTC-day streaks, achievement conditions, append-only XP ledger and
learning-activity history). Phase 5 adds deterministic, evidence-based learning insights
and recommendations, lightweight weekly study plans verified against real activity, and
real-data Dashboard/Progress integration.

## Phase 3.1 deliverables

### New files

**Backend**
- `backend/app/models/resource.py` — `SavedBook`, `SavedVideo`, `ResourceHistory`:
  owner-scoped via `profiles.id` foreign key with `ON DELETE CASCADE`, provider/resource
  check constraints, per-student unique constraints
  `uq_saved_books_profile_provider_resource` / `uq_saved_videos_profile_provider_resource`,
  non-empty checks, duration check, timestamps and query indexes
- `backend/alembic/versions/0004_resources.py` — migration `0004_resources` (revises
  `0003_documents`): creates `saved_books`, `saved_videos`, `resource_history`, constraints
  and four indexes, with full downgrade
- `backend/supabase/migrations/0004_resources_rls.sql` — RLS policies on all three tables
  for `authenticated`, scoped through `profiles.user_id = auth.uid()` with `using` and
  `with check`
- `backend/app/schemas/resources.py` — strict Pydantic schemas for `BookOut`,
  `BookSearchResponse`, `VideoOut`, `VideoSearchResponse`, save requests, discriminated
  `SavedBookOut | SavedVideoOut` list, history, and recommendation outputs with
  `score`/`matched_interests`/`matched_terms`/`reason`
- `backend/app/services/resources/base.py` — abstract `BookProvider` / `VideoProvider`
  interfaces and shared `httpx` request/JSON/status error mapping
- `backend/app/services/resources/google_books.py` — `GoogleBooksProvider` (`/books/v1/volumes`
  search with `startIndex`/`maxResults`, `/volumes/{id}` detail, optional API key)
- `backend/app/services/resources/open_library.py` — `OpenLibraryProvider` (`/search.json`
  page/limit pagination converted from offset/limit and sliced locally, `/works/...` and
  `/books/...` `.json` detail, real cover/ISBN metadata)
- `backend/app/services/resources/youtube.py` — `YouTubeProvider` (official `/youtube/v3/search`
  and `/videos` enrichment for ISO-8601 duration, `pageToken` pagination, key required),
  plus validated ISO-8601 duration parser
- `backend/app/services/resources/factory.py`, `__init__.py` — provider factories
  (`VideoProviderNotConfiguredError` when `YOUTUBE_API_KEY` is missing) and exports
- `backend/app/services/resources/service.py` — `ResourceService`: provider resolution,
  book/video search/detail, authoritative-metadata saves, duplicate/ownership handling,
  combined saved listing, history recording/listing, rule-based recommendations
- `backend/app/api/v1/routes/resources.py` — authenticated, validated, per-student
  rate-limited resource endpoints
- `backend/tests/resource_helpers.py` — in-memory `httpx.MockTransport` provider backend,
  payload builders, client/provider overrides and profile-interest seeding
- `backend/tests/test_resources_providers.py` — provider-layer tests: Google Books, Open
  Library and YouTube parsing, pagination, optional/required keys, missing metadata,
  invalid payloads/JSON, status/timeout/network error mapping, duration parsing
- `backend/tests/test_resources_api.py` — API tests: auth (401 on every route), OpenAPI
  paths, search/detail/pagination, save/unsave/duplicate, combined saved list, history,
  cross-student isolation, recommendations/basis/ranking/limits, provider failures,
  rate limit, validation and no-write-on-failure guarantees

**Modified files**
- `backend/app/core/config.py` — `youtube_api_key`, `google_books_api_key` and bounded
  `resource_http_timeout_seconds` (2–60, default 15)
- `backend/.env.example` — `YOUTUBE_API_KEY`, optional `GOOGLE_BOOKS_API_KEY`,
  `RESOURCE_HTTP_TIMEOUT_SECONDS` placeholders only
- `backend/app/core/errors.py` — safe resource provider error hierarchy:
  `VideoProviderNotConfiguredError` (`503 youtube_not_configured`), authentication (`503
  resource_provider_authentication_failed`), rate limit (`429
  resource_provider_rate_limited`), timeout (`504 resource_provider_timeout`), unavailable
  / invalid response (`502 resource_provider_unavailable` /
  `resource_provider_invalid_response`), `ResourceNotFoundError` (`404
  resource_not_found`), `DuplicateSavedResourceError` (`409 resource_already_saved`),
  `InvalidResourceQueryError` / `InvalidResourceProviderError` (`422`)
- `backend/app/models/__init__.py` — registers resource models for metadata/autogenerate
- `backend/app/api/deps.py` — provider dependencies and `get_resource_service`
- `backend/app/api/v1/router.py` — mounts the resources router under `/resources`
- `README.md`, `docs/ARCHITECTURE.md`, `docs/IMPLEMENTATION_PLAN.md`, this file

### Resources API (`/api/v1/resources`, all require a Supabase Bearer token)

| Method | Path | Behaviour |
|---|---|---|
| `GET` | `/books/search` | `q`, `provider=google_books\|open_library` (default `google_books`), `limit` 1–40, `offset`; returns attribution, `total`, pagination `next_offset`, real metadata; records `searched` history |
| `GET` | `/books/{provider}/{book_id}` | Provider detail (Open Library ids may contain `/`, e.g. `works/OL...W`); records `viewed`; 404 `resource_not_found` if missing |
| `POST` | `/books/saved` | `{provider?, provider_id}`; re-fetches authoritative metadata from the provider and stores a snapshot → 201 `SavedBookOut`; duplicate → `409 resource_already_saved` |
| `DELETE` | `/books/saved/{saved_id}` | Owner-scoped delete + `unsaved` history → 204; missing/foreign → `404 saved_resource_not_found` |
| `GET` | `/videos/search` | Official YouTube Data API only: `q`, `limit` 1–50, `page_token`; returns attribution, `next_page_token`, metadata/duration when reported; records `searched`; 503 `youtube_not_configured` if key absent |
| `GET` | `/videos/{video_id}` | YouTube detail; records `viewed`; 404 `resource_not_found` if missing |
| `POST` | `/videos/saved` | `{video_id}`; re-fetches authoritative metadata → 201 `SavedVideoOut`; duplicate → `409 resource_already_saved` |
| `DELETE` | `/videos/saved/{saved_id}` | Owner-scoped delete + `unsaved` → 204; missing/foreign → `404 saved_resource_not_found` |
| `GET` | `/saved` | Combined newest-first saved books/videos, `resource_type=book\|video` filter, `limit` 1–50, `offset`; discriminated by `resource_type` |
| `GET` | `/recommendations` | `media_type=all\|books\|videos`, `book_provider=google_books\|open_library`, `limit` 1–25; returns `interests`, `basis`, ranked `books`/`videos` with transparent `score`/`matched_interests`/`matched_terms`/`reason`, optional `message` |
| `GET` | `/history` | Owner-scoped paginated history (`resource_type`, `action`, `limit`, `offset`) |
| `POST` | `/history` | Explicitly record `searched` (needs `query`) or `viewed` (needs `provider_id`) → 201 |

Routes are also reachable unprefixed (`/resources/...`) because the existing app mounts
the v1 router both ways.

### Behavioural guarantees (verified by tests)

- **No invented metadata**: fields absent from provider responses stay `null`/`[]`;
  malformed/unidentifiable items are skipped; each result carries provider attribution
  (`Google Books API`, `Open Library API`, `YouTube Data API v3`).
- **Authoritative saves only**: saved snapshots come from a fresh provider detail/viewer
  call, never client-supplied metadata. Failed provider calls store no saved row and write
  no history. Duplicate saves are rejected by service pre-check and DB unique constraint.
- **Owner isolation**: every saved/history query filters by the current student's
  `profile.id`; foreign or missing saved ids/deletes/history are indistinguishable (404 or
  empty), verified across two students.
- **Personalization is transparent and rule-based**: uses only real `student_interests`
  (sorted; up to first three searched) or `profile.programme` fallback. With neither, no
  provider call is made and an explanatory empty response is returned. Scores come from
  literal keyword matches in title/subjects/description/people metadata; `score <= 0`
  items are excluded; items are ranked with explanation fields. No history/saved rows are
  written by a recommendations call, and no history/collaborative/semantic signal is used
  yet.
- **Safe failures**: provider errors map to safe `resource_provider_*` app errors without
  leaking keys, raw payloads or stack traces; YouTube unconfigured returns 503 for video
  operations but book discovery and `books` recommendations still work.
- **Rate limits (per student, in-process)**: book/video search 60/min, detail 60/min,
  save/unsave 30/min (book and video scopes separate), recommendations 20/min, explicit
  history POST 60/min.

### Deliberately not in Phase 3.1

- **No frontend Books/Videos workspace in Phase 3.1** (added in Phase 3.2 below).
- No live provider verification: no `YOUTUBE_API_KEY` or `GOOGLE_BOOKS_API_KEY` is present
  in this workspace. Provider tests use `httpx.MockTransport` and never touch the network.
- No live PostgreSQL/Supabase verification of migration `0004_resources` or
  `0004_resources_rls.sql`; the migration chain was executed on SQLite only, and RLS SQL
  was reviewed but not run against a real Supabase project.
- In Phase 3.1, recommendations did not use history/saved items or embeddings; Phase 3.3
  below adds bounded saved/searched/viewed signals. Provider response caching, upstream
  retry/backoff and semantic/collaborative signals remain unimplemented. Each request
  still hits the provider. Open Library pagination is approximated from offset/limit and
  sliced locally. YouTube quota consumption is real (see README quota notes).
- No YouTube scraping, transcripts or non-official sources; official YouTube Data API v3
  only. No additional video provider.

## Phase 3.2 deliverables — Books/Videos/Saved/History frontend

### New files
- `frontend/src/pages/BooksPage.tsx` — Discover Books workspace: provider filter, explicit
  submit + debounced auto-search (≥2 chars, guarded so submitted/auto queries never
  mismatch), loading skeleton, result grid, pagination with count/load-more/end state,
  empty/error/auth-expiry/provider-unavailable states with retry, recommendation panel
  and details dialog.
- `frontend/src/pages/VideosPage.tsx` — Learn Through Videos workspace with YouTube
  search, token pagination and repeated-token guard, real metadata labels, safe
  "Open on YouTube" links, recommendations, save/unsave and details dialog.
- `frontend/src/pages/SavedResourcesPage.tsx` — backend-persisted Saved Library with
  All/Books/Videos accessible tabs, pagination, empty/loading/error states, unsave removal
  refreshing cards and details dialogs.
- `frontend/src/pages/HistoryPage.tsx` — Resource History with resource-type tabs, action
  filter, cleared-filter empty state, offset pagination, timestamps and details dialog
  when an entry has a valid provider id (no fabricated titles or provider URLs).
- `frontend/src/hooks/useResources.ts` — user-scoped React Query keys, bounded
  `resourceRetry` (no retry for 4xx), `useDebouncedValue`, infinite queries for book/video
  search/saved/history, detail queries (`staleTime: 0` so each dialog open records a real
  view), recommendations query.
- `frontend/src/utils/resources.ts` — provider/action labels and tones, safe `http(s)` URL
  validation, API error title/message mapping (401 session-expired, 429 rate limit, 502/
  503/provider-unavailable, configuration errors), date/duration formatters, saved-index
  helpers, de-duplication and attribution helpers.
- `frontend/src/components/resources/` — `ResourceImage` (honest cover/thumbnail
  fallback), `ResourceSaveButton` (optimistic local override + mutation + invalidation),
  `BookCard`, `VideoCard`, `ResourceDetailsDialog` (dialog semantics, focus trap, Escape,
  focus restore, body scroll lock, retryable refresh, history/recommendation cache
  invalidation on recorded view), `ResourceCardSkeleton`, `RecommendationsPanel` (basis
  signals, recent activity, reasons, previously-viewed badge, empty/error/retry),
  `ResourceTabs` (keyboard accessible), `SavedResourceGrid`, `ResourcePagination`.
- `frontend/src/test/resourceFixtures.ts` and tests: `BooksPage.test.tsx`,
  `VideosPage.test.tsx`, `SavedResourcesPage.test.tsx`, `HistoryPage.test.tsx`,
  `routes/ResourceRoutes.test.tsx`.

### Modified files
- `frontend/src/types/api.ts` — typed book/video/saved/history/recommendation request and
  response interfaces.
- `frontend/src/services/api.ts` — `searchBooks`, `getBook` (encodes Open Library path
  ids), `saveBook`, `unsaveBook`, `searchVideos`, `getVideo`, `saveVideo`, `unsaveVideo`,
  `listSavedResources`, `getRecommendations`, `listResourceHistory`,
  `recordResourceHistory`.
- `frontend/src/routes/AppRoutes.tsx` and `frontend/src/routes/navigation.ts` — `/books`,
  `/videos`, `/saved`, `/history` wired inside the protected AppLayout; navigation labels
  updated (phase labels removed).
- `frontend/src/pages/DashboardPage.tsx` — removed stale "No recommendations yet"
  placeholder claiming assessment dependency; card links to `/books` and `/videos` and
  explains real signals.
- `frontend/src/routes/AppRoutes.test.tsx` — unauthenticated redirect coverage extended
  to `/books`, `/videos`, `/saved`, `/history`.

## Phase 4 deliverables — Assessments and gamification

### New files

**Backend**
- `backend/app/models/assessment.py` — `Assessment`, `AssessmentQuestion`,
  `AssessmentAttempt`, `AttemptAnswer`: owner-scoped through `profiles.id`, checks on
  type/difficulty/language/status/counts/points, unique `(assessment_id, position)` and
  `(attempt_id, question_id)`, indexes for listing.
- `backend/app/models/gamification.py` — `AchievementDefinition`, `StudentAchievement`,
  `XpTransaction`, `LearningActivity`, `StudyPlan`, `StudyPlanItem`: unique idempotency
  keys, unique `(profile_id, achievement_id)`, unique `(profile_id, source_type, source_id)`
  activity, UTC date fields, check constraints and indexes.
- `backend/app/services/assessments/` — generation, strict AI structured schemas
  (`AIQuestionBatch` / `AIQuestionItem`, `extra="forbid"`), request/grounding validation,
  deterministic objective grading, normalized exact-match + structured AI evaluation for
  short answers, needs-review handling, atomic idempotent submission, rewards, results,
  history and grounded mistake explanations.
- `backend/app/services/gamification/` — `rules.py` (central XP constants, level
  thresholds/titles, achievement catalogue and condition constants), XP ledger, UTC-day
  streak calculation, achievement evaluation, summaries and dashboards.
- `backend/app/services/personalization/` — deterministic `insights.py` (topic
  classification with evidence thresholds, repeated mistakes, weak question types, trend,
  evidence-based recommendations) and `plans.py` (weekly Monday–Sunday UTC study plans,
  verified completion rules).
- `backend/app/schemas/assessment.py`, `gamification.py`, `personalization.py` and
  `common.py` (`UtcDatetime` validator) — strict request/response contracts.
- `backend/app/api/v1/routes/assessments.py`, `gamification.py`, `personalization.py` —
  authenticated, validated, per-student rate-limited endpoints.
- `backend/alembic/versions/0005_assessments_gamification.py` — additive migration
  creating the ten Phase 4/5 tables with constraints and indexes, plus full downgrade.
- `backend/supabase/migrations/0005_assessments_gamification_rls.sql` — RLS on all ten
  tables: owner-scoped read-only policies through `profiles.user_id = auth.uid()`;
  achievement definitions are read-only for authenticated users; all Phase 4/5 tables
  are non-client-writable (backend service only writes).
- `backend/tests/assessment_helpers.py` and `backend/tests/test_assessments.py` (25
  tests), `test_gamification.py` (11 tests), `test_personalization.py` (19 tests).

**Frontend**
- `frontend/src/pages/AssessmentsPage.tsx` — dashboard stats, in-progress resume,
  recommended topics, `?topic=` prefill, creation, available assessments, topic
  performance bars with evidence gate, history panel.
- `frontend/src/pages/AssessmentTakePage.tsx` — overview/start, attempt-taking flow with
  accessible question navigation/progress, draft persistence, before-unload guard,
  submit confirmation dialog with focus handling, inline submit errors, redirect of
  already-submitted attempts to results.
- `frontend/src/pages/AssessmentResultsPage.tsx` — score/provisional-score states,
  counts, time, rewards/level-up/new achievements, topic performance, full answer review
  with sources and grading method, "Explain my mistake" for incorrect answers only,
  refresh, loading/error/missing-id states.
- `frontend/src/pages/GamificationPage.tsx` — XP/level/progress, current/best streaks and
  active-today, earned vs locked badges, XP rules, paginated XP ledger and learning
  activity history, honest empty states.
- `frontend/src/pages/StudyPlanPage.tsx` — weekly plan status/generation, plan progress
  and tasks with real "Verify & mark complete" actions or suggestion-only labels,
  insights (overall, strengths, topics to revisit, repeated mistakes, weak question
  types, trend, insufficient-data notes) and recommendation cards.
- `frontend/src/components/assessments/AssessmentForm.tsx`,
  `AttemptHistoryPanel.tsx`; `frontend/src/components/gamification/AchievementCard.tsx`;
  `frontend/src/components/learning/RecommendationCard.tsx`.
- `frontend/src/hooks/useAssessments.ts`, `useGamification.ts`,
  `usePersonalization.ts`; `frontend/src/utils/learning.ts`; `frontend/src/test/learningFixtures.ts`.
- Tests: `AssessmentsPage.test.tsx` (7), `AssessmentTakePage.test.tsx` (13),
  `AssessmentResultsPage.test.tsx` (11), `GamificationPage.test.tsx` (7),
  `StudyPlanPage.test.tsx` (16), `DashboardPage.test.tsx` (7), `ProgressPage.test.tsx`
  (9), `routes/LearningRoutes.test.tsx` (6).

### Modified files
- `backend/app/core/errors.py` — `AssessmentNotSubmittedError` (409), invalid attempt
  answer (422), verified-activity-required (409), unsupported plan completion (409).
- `backend/app/core/config.py`, `backend/app/api/deps.py`,
  `backend/app/api/v1/router.py`, `backend/app/models/__init__.py` — wiring and exports.
- `backend/app/services/dashboard_service.py`, `backend/app/schemas/profile.py` —
  additive `gamification` and `insights` sections derived only from real records.
- `frontend/src/types/api.ts`, `frontend/src/services/api.ts` — typed Phase 4/5 API
  methods.
- `frontend/src/pages/DashboardPage.tsx`, `ProgressPage.tsx` — real assessment
  performance, recent attempts, strongest topics, topics to revisit, XP/streak/badges,
  suggested next activity, and honest empty/degraded states.
- `frontend/src/routes/AppRoutes.tsx`, `navigation.ts` — routes wired inside the
  protected layout; planned placeholders removed; Study Plan navigation added.
- `frontend/src/routes/AppRoutes.test.tsx` — unauthenticated redirects extended to all
  new routes.

### API endpoints (under `/api/v1`, all require a Supabase Bearer token)

| Method | Path | Behaviour |
|---|---|---|
| `GET` | `/assessments/dashboard` | Real stats, recommended topics, ready documents, recent/in-progress attempts |
| `GET` | `/assessments/history` | Owner-scoped attempt history (`status`, `assessment_id`, `limit` 1–50, `offset`) |
| `POST` | `/assessments/generate` | AI-generate topic- or document-grounded assessment → 201; 10/min |
| `GET` | `/assessments` | List owned assessments (`limit` 1–50, `offset`) |
| `GET` | `/assessments/{assessment_id}` | Assessment metadata/questions without answers |
| `POST` | `/assessments/{assessment_id}/attempts` | Start or resume an in-progress attempt → 201 |
| `GET` | `/assessments/{assessment_id}/attempts/{attempt_id}` | Owned attempt with questions (no answers) |
| `POST` | `/assessments/{assessment_id}/attempts/{attempt_id}/submit` | Validate, grade, persist and reward atomically; idempotent on retry; 30/min |
| `GET` | `/assessments/{assessment_id}/attempts/{attempt_id}/results` | Result, topic performance, answer review and rewards |
| `POST` | `/assessments/{assessment_id}/attempts/{attempt_id}/questions/{question_id}/explain` | Grounded AI explanation for an incorrect answer; 15/min |
| `GET` | `/gamification/dashboard` | Summary, achievements, XP rules, recent XP/activity, accuracy stats |
| `GET` | `/gamification/summary` | Compact XP/level/streak/badge summary |
| `GET` | `/gamification/xp` | Paginated append-only XP ledger (`limit` 1–100, `offset`) |
| `GET` | `/gamification/activity` | Paginated verified learning activity (`limit` 1–100, `offset`) |
| `GET` | `/learning/insights` | Overall/topic/weakness/trend analysis and recommendations |
| `GET` | `/study-plan` | Current weekly plan or `null` with `can_generate` and explanatory note |
| `POST` | `/study-plan/generate` | Create or return this week's plan; 20/min |
| `POST` | `/study-plan/items/{item_id}/complete` | Verify real matching activity and complete a supported task; 60/min |

Read endpoints are limited to 120/min per student (in-process sliding window).

### Behavioural guarantees verified by tests
- **Generation**: request validation (1–6 topics, 1–15 questions, allowed types,
  difficulty, language, ≤6,000-char material, ready owned document); at least one topic or
  document; strict AI schema validation (option counts/uniqueness, answer-option match,
  duplicate prompts, document page/slide references, no invented sources); AI unavailable
  → safe error, nothing stored. Gemini is used only through the existing `AIProvider`
  abstraction.
- **No answer leakage**: assessment list/detail, attempt take and history payloads never
  include correct answers, explanations or grading data.
- **Grading**: MCQ, multiple-select and true/false are graded deterministically; short
  answers use normalized exact match first, then structured AI evaluation; low confidence,
  uncertainty, invalid output or AI unavailability produce `needs_review` with no invented
  score and `percentage: null` (provisional) while points/counts stay real.
- **Atomic, idempotent submission**: ownership checks (missing/foreign → 404); answer
  validation against the attempt's questions; conditional `in_progress → submitted`
  claim; answers, totals, XP ledger entries, learning activity, achievements and level
  evidence written in one transaction; retries/resubmissions return the stored result
  without regrading or double-awarding; rollback leaves no partial rows.
- **XP/levels/streaks/badges**: central constants; append-only idempotent ledger; level
  thresholds 0–5000 with 12 titles; streaks from distinct UTC `activity_date` values
  (same-day activities count once, gaps reset, alive only if latest activity is today or
  yesterday); badge conditions evaluated from real evidence with unique awards
  (`first_assessment`, `first_perfect_score`, `five_assessments`, `ten_assessments`,
  `three_day_streak`, `seven_day_streak`, `consistent_learner`, `topic_mastery` needing
  ≥3 graded answers and ≥80% accuracy); new users see zero values with no invented
  progress.
- **Insights/recommendations/plans**: derived only from real persisted profile,
  assessment/answer, document/practice, verified activity and resource records; topic
  status requires ≥3 graded answers; single low scores are not labelled permanent
  weaknesses; recommendations carry evidence and real action routes; study plans are
  deterministic Monday–Sunday UTC, return the existing plan within a week, never guarantee
  improvement, auto-complete supported assessment tasks only with post-plan submitted
  evidence, and reject unsupported completion (`409 plan_completion_not_supported`) or
  unverified completion (`409 verified_activity_required`); missing/foreign items → 404;
  opening a resource is never counted as mastery.

### Deliberately not in Phases 4–5
- Live Gemini generation/grading/explanation and live Supabase/PostgreSQL execution were
  not exercised (no credentials in this workspace). Backend tests use injected fake AI
  providers; frontend tests mock the typed API client.
- No live semantic grading evaluation dataset or real-student efficacy study; study-plan
  copy makes no improvement guarantees.
- No frontend i18n framework; AI-generated assessment content supports `en`/`ta`.
- No push notifications/reminders, external job queue, or multi-process rate limiter.

## Phase 4/5 verification actually run

| Check | Command | Result |
|---|---|---|
| Dependency consistency | `backend\.venv\Scripts\python.exe -m pip check` | `No broken requirements found.` |
| Backend tests | `backend\.venv\Scripts\python.exe -m pytest -q` | **654 passed** (599 previous + 25 assessments + 11 gamification + 19 personalization) |
| Alembic migration chain (temp SQLite DB) | `alembic upgrade head` → `alembic check` → `alembic downgrade base` | upgrade reached `0005_assessments_gamification`; `No new upgrade operations detected.`; downgrade to base succeeded; temp DB removed |
| FastAPI startup + probes (temp SQLite) | `TestClient(app)` on `/health`, `/openapi.json`, unauthenticated `/api/v1/assessments/dashboard`, `/assessments/history`, `/gamification/dashboard`, `/gamification/xp`, `/learning/insights`, `/study-plan` | `/health` 200 `database: connected`, `auth_configured: false`, `ai_configured: false`; OpenAPI 200 with 105 paths incl. Phase 4/5 routes; all unauthenticated probes returned **401 `not_authenticated`** |
| Frontend typecheck | `npm run typecheck` | **0 errors** |
| Frontend tests | `npx vitest run --reporter=dot` | **151 passed** (21 files: 75 previous + 76 new Phase 4/5 page/component/route tests) |
| Frontend build | `npm run build` | **Succeeded** (Vite 5.4.21; 2124 modules; >500 kB chunk-size warning only) |
| Config audit | `.env*` files in `backend/` and `frontend/` | Only `.env.example` in each; no real `.env`, keys or credentials |

**Not verified live (honest gaps):** no `GEMINI_API_KEY`, Supabase project or PostgreSQL
instance exists in this workspace, so real Gemini assessment generation, semantic
short-answer evaluation, grounded mistake explanations, Supabase auth/session expiry,
PostgreSQL execution of migration `0005_assessments_gamification` and enforcement of
`0005_assessments_gamification_rls.sql` were **not** run. The migration chain was checked
on SQLite only; RLS SQL was reviewed but not executed. Real-device responsive and
screen-reader testing was not performed; UI tests run in jsdom with keyboard/focus
assertions.

## Phase 3.3 deliverables — Activity-aware personalization

### Modified files
- `backend/app/services/resources/service.py` — recommendation engine extension:
  bounded owner-scoped activity loading (up to 3 saved books/videos per type, 3 distinct
  `searched` queries, 2 unique `viewed` resources per type fetched from the same
  providers; saved items excluded from duplicate viewed signals; provider failures drop
  that signal only); preserves Phase 3.1 interest/programme queries and weights; adds
  weighted literal activity matches capped at 1.5/source and 4.0 total, recurring-topic
  bonus for tokens found in ≥2 distinct sources (0.3 each, max 0.6), previously-viewed
  penalty (up to 1.0), saved-candidate exclusion, and diversity penalty (0.35 per
  overlapping selected title token, max 0.7) during top-N selection; adds
  `matched_activity`, `recurring_terms` in explanations, `basis` labels and additive
  `score_breakdown`; no inferred mastery/sensitive traits; no history writes.
- `backend/app/schemas/resources.py` — `RecommendationActivityOut` and additive fields
  `activity` on `RecommendationsOut`; `matched_activity`, `score_breakdown`,
  `previously_viewed` on recommended book/video outputs (existing fields preserved).
- `backend/tests/test_recommendations_personalization.py` — 13 tests covering saved/
  viewed/searched signal ranking, no-double-counting, recurring-topic bonus, fallback when
  activity is insufficient/absent, explanation/basis content, empty history, provider
  failure tolerance, cross-student isolation, invalid upstream responses and rate limits.

### Deliberately not in Phase 3.3
- No embeddings/semantic similarity or collaborative filtering; all signals are literal
  stored profile/activity data and literal provider metadata matches.
- No inferred mastery, ability, learning-style or sensitive-trait deductions; views,
  searches and saves remain distinct literal signals.
- No live provider or PostgreSQL/RLS verification (no credentials in this workspace).
- No provider response cache, upstream 429 retry/backoff or multi-process rate limiter.

## Phase 2.3 deliverables

### New files

**Backend**
- `backend/app/models/document.py` — `Document` (status lifecycle
  `uploaded/queued/extracting/chunking/embedding/ready/failed/deleting`, file metadata,
  safe error fields, embedding provenance), `DocumentChunk` (ordering, content, page/slide
  number, section title, token count, embedding vector), `DocumentSummary`,
  `DocumentFlashcard`, `DocumentPracticeQuestion`; all owner-scoped via `profiles.id`
  with cascading foreign keys
- `backend/app/schemas/documents.py` — upload/list/detail/status/content models,
  `CitationOut`, `DocumentQaRequest`/`DocumentQaResponse`, document id normalisation
- `backend/app/schemas/study.py` — strict structured summary content models for all six
  summary types, flashcard and practice-question request/response models (practice list
  responses omit answers and explanations)
- `backend/app/services/storage/` — `DocumentStorage` abstraction (`base.py`),
  `SupabaseDocumentStorage` (private bucket via server-side service-role key, paths
  `<sanitized user id>/<document_id>.<pdf|pptx>`), `LocalDocumentStorage` (git-ignored
  `backend/storage/` dev/test fallback), factory that refuses unconfigured storage in
  production
- `backend/app/services/documents/validation.py` — extension, MIME, magic-byte signature
  and configurable size validation; honest rejection of legacy `.ppt` and unsupported files
- `backend/app/services/documents/extraction.py` — PyMuPDF PDF and python-pptx PPTX text
  extraction preserving page/slide numbers and headings; detects encrypted PDFs and
  no-text/image-only PDFs (reports OCR-not-implemented honestly; never invents text)
- `backend/app/services/documents/chunking.py` — configurable sentence/paragraph-aware
  chunking with overlap, page/slide boundary handling and token counts
- `backend/app/services/embeddings/` — `EmbeddingProvider` abstraction (`base.py`),
  `GeminiEmbeddingProvider` using the official `google-genai` SDK with batching,
  configurable output dimension and validation of count/dimension/finite numeric values
  (`gemini_embedding.py`), provider factory (`factory.py`)
- `backend/app/services/documents/processor.py` — background processing pipeline with
  explicit stage statuses, idempotent chunk replacement, `ready` only after extraction +
  chunking + embedding, safe failure recording, retry support
- `backend/app/services/documents/service.py` — owner-scoped upload/list/get/status/
  content/retry/delete (deletes stored file and cascades generated material), duplicate
  handling
- `backend/app/services/documents/rag.py` — owner-scoped similarity retrieval
  (`<=>` pgvector SQL on PostgreSQL; Python cosine similarity on SQLite), context packing,
  citation extraction/validation and source metadata
- `backend/app/services/documents/rag_prompt.py` — grounded prompt separating document
  evidence from general explanation, exact citation format rules, English/Tamil
- `backend/app/services/documents/qa.py` — grounded Q&A orchestration
- `backend/app/services/study/grounding.py` — shared chunk packing / segment helpers
  (map-reduce and hierarchical condensing, no silent truncation)
- `backend/app/services/study/summaries.py`, `flashcards.py`, `practice.py`,
  `prompts.py` — structured, grounded, deduplicated study-material generation; saved and
  cached per document/student/language; practice auto-grading (MCQ) and self-review
- `backend/app/api/v1/routes/documents.py` — authenticated, validated, rate-limited,
  paginated document/Q&A/summary/flashcard/practice endpoints (see below)
- `backend/alembic/versions/0003_documents.py` — migration `0003_documents` (tables, FKs,
  checks, indexes, pgvector `Vector(EMBEDDING_DIMENSION)` on PostgreSQL, JSON embedding
  fallback on SQLite)
- `backend/supabase/migrations/0003_documents_rls.sql` — owner-scoped read-only RLS
  policies for all Phase 2.3 tables through `profiles.user_id = auth.uid()`, plus private
  owner-folder read-only Storage policies
- `backend/tests/document_helpers.py` — fake embedding/AI/storage helpers and overrides
- `backend/tests/test_document_validation.py`, `test_document_extraction.py`,
  `test_document_chunking.py`, `test_embeddings.py`, `test_documents_api.py`,
  `test_documents_pipeline.py`, `test_document_rag.py`, `test_study_materials.py` —
  Phase 2.3 backend test suites

**Frontend**
- `frontend/src/hooks/useDocuments.ts` — TanStack Query hooks/keys for documents, ready
  documents, status polling, content, summaries, flashcards and practice questions
- `frontend/src/utils/materials.ts` — status labels/tones, upload validation, formatting,
  citation/source labels, safe error messages
- `frontend/src/components/materials/DocumentUploader.tsx` — drag-and-drop and file-picker
  upload, client-side type/size validation, file info, real XHR upload progress, honest
  OCR/legacy-`.ppt` notice
- `frontend/src/components/materials/DocumentList.tsx` — document list with type/status
  badges, processing indicator, retry for failed documents, two-step delete confirmation,
  status filter, load more, empty/loading/error states
- `frontend/src/components/materials/DocumentWorkspace.tsx` — document detail shell with
  processing stage tracker, failed state with retry, and tabs
- `frontend/src/components/materials/SummaryPanel.tsx` — short/detailed/section summaries,
  key points, definitions and revision notes; copy, regenerate, delete, EN/TA
- `frontend/src/components/materials/FlashcardsPanel.tsx` — generate flashcards and study
  one card at a time (reveal/hide, previous/next, progress, delete)
- `frontend/src/components/materials/PracticeQuizPanel.tsx` — generate questions, take a
  quiz, submit answers, show real auto-graded score and explanations after submission
- `frontend/src/components/materials/ContentPreviewPanel.tsx` — paginated extracted chunks
  with page/slide/section metadata
- `frontend/src/components/assistant/DocumentPicker.tsx` — composer document picker for
  selecting one or more ready documents
- `frontend/src/pages/StudyMaterialsPage.tsx` — "My Study Materials" workspace page
- `frontend/src/pages/StudyMaterialsPage.test.tsx` — 6 workspace component tests
- `frontend/src/pages/AssistantGrounding.test.tsx` — 3 grounded-assistant tests

### Modified files

**Backend**
- `backend/app/models/__init__.py`, `backend/app/schemas/assistant.py` (message
  `document_ids`, conversation `active_document_ids`, message citations/sources),
  `backend/app/services/assistant_service.py` (grounded exchange, persisted citations),
  `backend/app/api/v1/routes/assistant.py`, `backend/app/api/deps.py`,
  `backend/app/core/config.py`, `backend/app/core/errors.py`, `backend/app/main.py`,
  `backend/app/api/v1/routes/health.py`, `backend/.env.example`, `backend/requirements.txt`

**Frontend**
- `frontend/src/types/api.ts` — document, citation, summary, flashcard, practice and
  grounded-assistant types
- `frontend/src/services/api.ts` — documents CRUD/status/content/upload (multipart with
  progress), Q&A, summaries, flashcards, practice, optional `documentIds` on `sendMessage`
- `frontend/src/pages/AssistantPage.tsx` — document picker, per-conversation grounding
  selection, source navigation to `/materials`
- `frontend/src/components/assistant/MessageBubble.tsx` — source chips on grounded replies
- `frontend/src/components/common/Badge.tsx` — `danger` tone
- `frontend/src/routes/AppRoutes.tsx` — `/materials` renders `StudyMaterialsPage`
- `frontend/src/routes/navigation.ts` — removed the planned tag from My Study Materials
- `frontend/src/pages/AssistantPage.test.tsx` — wrapped render helper in `MemoryRouter`
  (assertions unchanged)

**Docs**
- `README.md`, `docs/ARCHITECTURE.md`, `docs/IMPLEMENTATION_PLAN.md`, this file

### Documents API (`/api/v1/documents`, all require a Supabase Bearer token)

| Method | Path | Behaviour |
|---|---|---|
| `POST` | `/documents` | Multipart `file` upload (PDF/PPTX) → 201 `DocumentOut`; validates type/signature/size, stores privately, schedules background processing |
| `GET` | `/documents` | Paginated list of caller's documents (`limit`, `offset`, optional `status`) |
| `GET` | `/documents/{id}` | Document metadata (404 if missing or foreign) |
| `GET` | `/documents/{id}/status` | Processing status for polling |
| `GET` | `/documents/{id}/content` | Paginated extracted chunks with page/slide/section metadata |
| `POST` | `/documents/{id}/retry` | Retry processing of a `failed` document → 202 |
| `DELETE` | `/documents/{id}` | Delete stored file + document and cascaded study material → 204 |
| `POST` | `/documents/qa` | Grounded Q&A over owned ready documents (`question`, `document_ids`, optional `language`) → `answer`, verified `citations`, `sources`, provider/model |
| `POST` | `/documents/{id}/summaries` | Generate or load cached summary (`summary_type`, `language`, `regenerate`) → `{summary, cached}` |
| `GET` | `/documents/{id}/summaries` | List saved summaries |
| `GET`/`DELETE` | `/documents/{id}/summaries/{summary_id}` | Get/delete a saved summary |
| `POST` | `/documents/{id}/summaries/{summary_id}/regenerate` | Regenerate a saved summary |
| `POST` | `/documents/{id}/flashcards` | Generate grounded flashcards (`count` 1–30, `language`) with duplicate skipping |
| `GET` | `/documents/{id}/flashcards` | Paginated list |
| `GET`/`DELETE` | `/documents/{id}/flashcards/{flashcard_id}` | Get/delete one flashcard |
| `POST` | `/documents/{id}/practice-questions` | Generate practice questions (`count`, `language`, `question_types`) with duplicate skipping |
| `GET` | `/documents/{id}/practice-questions` | Paginated list with answers/explanations hidden |
| `GET` | `/documents/{id}/practice-questions/{question_id}` | Get one question (answers hidden) |
| `POST` | `/documents/{id}/practice-questions/submit` | Submit answers → per-question auto-grading / self-review results with correct answers and explanations |

Assistant integration: `POST /api/v1/assistant/conversations/{id}/messages` accepts optional
`document_ids` (omitted keeps selection, `[]` clears, list replaces after ownership/ready
validation). Conversations expose `active_document_ids`; assistant messages expose verified
`citations` and `sources`.

Safe error codes added: `409 document_not_ready` / `duplicate_document`,
`413 document_too_large`, `415 unsupported_document_type`, `422 invalid_document` /
`section_structure_unavailable` / `document_too_large_for_summary`,
`503 embeddings_not_configured`, `502 ai_invalid_response`, `429 ai_rate_limited`.
Per-student rate limits: Q&A 20/min, summary generation/regeneration 30/min, flashcards
15/min, practice generation 15/min, assistant messages 20/min; upload/list/CRUD also
limited.

### Deliberately not in 2.3

- No OCR for scanned/image-only PDFs (they fail honestly with a clear message).
- No legacy `.ppt` support (rejected honestly).
- No streaming replies or automatic retry/backoff on upstream 429s.
- No live Gemini, Supabase Storage or PostgreSQL/pgvector verification: no credentials or
  database are present in this workspace. Backend tests use fake AI/embedding/storage
  providers and record generated SQL; SQLite does not validate pgvector behaviour.
- Processing runs via FastAPI `BackgroundTasks` in the API process (no external queue);
  production scaling would need a worker/queue.

## Phase 2.2 deliverables

### New files

**Backend**
- `backend/app/models/assistant.py` — `Conversation` and `Message` SQLAlchemy models:
  FK to `profiles.id` (`ON DELETE CASCADE`), `language` (`en`/`ta`), unique
  `(conversation_id, position)`, check constraints on role/language/length/position,
  timestamps, assistant provenance (`provider`, `model`, token counts)
- `backend/app/schemas/assistant.py` — `ConversationCreate` / `ConversationUpdate`
  (at least one field, non-null, trimmed, max lengths), `MessageCreate` (1–4000 chars),
  `ConversationOut`, `MessageOut`, `ConversationDetailOut`, `SendMessageResponse`
- `backend/app/services/assistant_prompt.py` — `build_system_prompt(profile, language)`:
  tutor rules + real profile fields (programme, year, semester, academic level, learning
  style, interests) + explicit English/Tamil response rule
- `backend/app/services/assistant_service.py` — `AssistantService` (list/create/get/
  update/delete conversations, send message); profile-scoped ownership, auto-title from
  the first user message, bounded recent history (`MAX_HISTORY_MESSAGES = 20`,
  `MAX_HISTORY_CHARS = 24_000`), atomic user+assistant persistence only after a usable AI
  response, conflict retry on position races
- `backend/app/api/v1/routes/assistant.py` — six authenticated endpoints under
  `/api/v1/assistant` (see below)
- `backend/alembic/versions/0002_assistant.py` — migration `0002_assistant`
  (down revision `0001_initial`): tables, FKs, checks, unique position, index
  `ix_conversations_profile_updated`
- `backend/supabase/migrations/0002_assistant_rls.sql` — Row Level Security policies so
  `conversations` / `messages` are only visible to `auth.uid()`'s profile (defence in depth)
- `backend/tests/test_assistant.py` — 56 tests covering auth, CRUD/validation, ownership
  isolation, persistence/ordering, context limits, language, provider failures and rate
  limiting

**Frontend**
- `frontend/src/hooks/useAssistant.ts` — TanStack Query hooks/keys for conversations,
  conversation detail and AI status
- `frontend/src/components/assistant/MessageBubble.tsx` — user/assistant bubbles, safe
  lightweight Markdown rendering (no raw HTML injection), pending/failed states, typing
  indicator
- `frontend/src/components/assistant/ConversationSidebar.tsx` — conversation list,
  new chat, inline rename, two-step delete confirmation, loading/error/empty states
- `frontend/src/pages/AssistantPage.tsx` — responsive chat workspace: collapsible mobile
  history drawer, language selector (English/Tamil), starter prompts, composer with
  Enter-to-send, sending state, failure panel with Retry / Edit message, AI-not-configured
  banner that disables the composer while saved conversations stay readable
- `frontend/src/pages/AssistantPage.test.tsx` — 6 component tests

### Modified files

**Backend**
- `backend/app/models/__init__.py` — exports `Conversation`, `Message` and constants
- `backend/app/core/errors.py` — added `ConflictError` (409 `conflict`)
- `backend/app/api/deps.py` — added `get_assistant_service` dependency
- `backend/app/api/v1/router.py` — mounts the assistant router

**Frontend**
- `frontend/src/types/api.ts` — conversation, message, send-response and `AIStatus` types
- `frontend/src/services/api.ts` — `getAIStatus`, `listConversations`,
  `createConversation`, `getConversation`, `updateConversation`, `deleteConversation`,
  `sendMessage`
- `frontend/src/routes/AppRoutes.tsx` — `/assistant` now renders `AssistantPage`
- `frontend/src/routes/navigation.ts` — removed the `Phase 2` planned tag from AI Assistant

**Docs**
- `README.md`, `docs/ARCHITECTURE.md`, `docs/IMPLEMENTATION_PLAN.md`, this file

### Assistant API (`/api/v1/assistant`, all require a Supabase Bearer token)

| Method | Path | Behaviour |
|---|---|---|
| `POST` | `/conversations` | Create (optional `title`, `language`; language defaults to profile preference) → 201 |
| `GET` | `/conversations` | List only the caller's conversations, most recently updated first |
| `GET` | `/conversations/{id}` | Conversation + ordered messages (404 `conversation_not_found` if missing or foreign) |
| `PATCH` | `/conversations/{id}` | Rename and/or change language (≥1 field) |
| `DELETE` | `/conversations/{id}` | Delete conversation and its messages → 204 |
| `POST` | `/conversations/{id}/messages` | Persist the user message + assistant reply atomically after the AI call succeeds |

Behavioural guarantees verified by tests:

- **Ownership**: every query is scoped by `profile_id` derived from the verified JWT.
  Another student's conversation is indistinguishable from a missing one (404).
- **Atomic exchange**: the AI provider is called first; the user and assistant messages are
  committed together only after a valid reply. A provider error (timeout 504, rate limit
  429, invalid response 502, auth 503, not configured 503) leaves the conversation with
  zero new rows and no title change, so a failed send never shows a fake reply and a retry
  cannot create duplicates.
- **Ordering**: messages have contiguous per-conversation `position` values (1, 2, 3…);
  concurrent exchange inserts retry once with fresh positions (409 `conflict` if still
  contended).
- **Context**: the provider receives the newest turns that fit within 20 messages and
  24,000 characters (including the new message), always starting with a student turn.
- **Language**: each conversation is `en` or `ta`; the system prompt instructs the reply
  language, and PATCHing `language` changes the next reply.
- **Rate limits**: message sends 20/min per student; conversation create 30/min and
  patch/delete 60/min via the existing limiter dependency.
- **Auto-title**: the first user message sets the title (60 chars max, `…` if truncated)
  only while the title is still the default `"New conversation"`.

### Deliberately not in 2.2

- No streaming responses (replies arrive as a single JSON response).
- No document upload, extraction, summarisation, embeddings, or RAG; the assistant answers
  from general knowledge plus the student's profile, not from course materials.
- No live Gemini call was made during verification (no API key present). The full route
  and persistence flow is tested with an injected fake `AIProvider`; the real
  `GeminiProvider` is covered by the Phase 2.1 tests with a fake SDK client.

## Verification actually run (Phases 3.2 + 3.3)

| Check | Command | Result |
|---|---|---|
| Dependency consistency | `backend\.venv\Scripts\python.exe -m pip check` | `No broken requirements found.` |
| Backend tests | `backend\.venv\Scripts\python.exe -m pytest -q` | **599 passed** (586 Phase 1–3.1 + 13 Phase 3.3 personalization tests) |
| Alembic migration chain (temp SQLite DB) | `alembic upgrade head` → `alembic check` → `alembic downgrade base` | upgrade reached `0004_resources`; `No new upgrade operations detected.`; downgrade to base succeeded; temp DB removed |
| Frontend typecheck | `npm run typecheck` | **0 errors** |
| Frontend tests | `npm test -- --run` | **75 passed** (13 files: 48 previous + 27 new resource page/component/route tests; API client mocked, `ApiError` preserved) |
| Frontend build | `npm run build` | **Succeeded** (Vite 5.4.21; 2112 modules; >500 kB chunk-size warning only) |
| Real server boot | temp SQLite `DATABASE_URL` + `uvicorn app.main:app --port 8012` + probes | `/health` 200 `{"status":"ok","database":"connected","auth_configured":false,"ai_configured":false}`; OpenAPI lists 22 resource paths (11 prefixed `/api/v1/resources/...` + 11 unprefixed); unauthenticated `/api/v1/resources/books/search?q=python`, `/videos/search?q=python`, `/saved`, `/history`, `/recommendations` all returned **401**; server stopped and temp DB removed |
| Config audit | `.env*` files in `backend/` and `frontend/` | Only `.env.example` in each; no real `.env` or secret |

**Not verified live (honest gaps):** no `YOUTUBE_API_KEY` or `GOOGLE_BOOKS_API_KEY` exists
in this workspace, so real Google Books/Open Library/YouTube HTTP requests, live quotas
and provider schema drift were **not** exercised; backend provider tests use mocked HTTP
transports and frontend tests mock the API client. No Supabase/PostgreSQL project is
configured, so `0004_resources`, `0004_resources_rls.sql`, Supabase auth/session expiry
and PostgreSQL RLS enforcement were not executed live; the migration chain ran on SQLite
only. Real browser/device responsive and screen-reader testing was not performed; UI
tests run in jsdom with keyboard/focus assertions.

## Verification actually run (Phase 3.1)

| Check | Command | Result |
|---|---|---|
| Dependency consistency | `backend\.venv\Scripts\python.exe -m pip check` | `No broken requirements found.` |
| Backend tests | `backend\.venv\Scripts\python.exe -m pytest -q` | **586 passed** (489 existing Phase 1–2.3 + 97 new Phase 3.1) |
| Phase 3.1 tests only | `backend\.venv\Scripts\python.exe -m pytest tests/test_resources_providers.py tests/test_resources_api.py -q` | **97 passed** |
| Alembic migration chain (temp SQLite DB) | `alembic upgrade head` → `alembic check` → `alembic downgrade base` | upgrade reached `0004_resources`; `No new upgrade operations detected.`; downgrade to base succeeded; temp DB removed |
| Frontend typecheck | `npm run typecheck` | **0 errors** |
| Frontend tests | `npm test` | **48 passed** (same 8 files; no frontend code changed in 3.1) |
| Frontend build | `npm run build` | **Succeeded** (Vite 5.4.21; 2096 modules; same >500 kB chunk-size warning) |
| Real server boot | `uvicorn app.main:app --port 8011` + HTTP probes | `/health` 200 `{"status":"ok",...,"database":"connected","auth_configured":false,"ai_configured":false}`; `/openapi.json` lists all `/api/v1/resources/...` paths; unauthenticated `GET /api/v1/resources/books/search?q=python`, `/videos/search?q=python`, `/saved`, `/history` all returned **401**; server stopped after probe |
| Config audit | `Get-ChildItem -Force -Filter ".env*"` in `backend/` and `frontend/` | Only `.env.example` exists in each; no real `.env` or secret |

**Not verified live (honest gaps):** no `YOUTUBE_API_KEY` or `GOOGLE_BOOKS_API_KEY` exists in
this workspace, so real Google Books/Open Library/YouTube HTTP requests, live quotas and
provider payload drift were **not** exercised; all provider tests use mocked HTTP transports.
No Supabase/PostgreSQL instance is configured, so `0004_resources` and
`0004_resources_rls.sql` were not executed against PostgreSQL or RLS-enforced queries; the
migration chain ran on SQLite only.

## Verification actually run (Phase 2.3)

| Check | Command | Result |
|---|---|---|
| Dependency consistency | `backend\.venv\Scripts\python.exe -m pip check` | `No broken requirements found.` |
| Backend tests | `backend\.venv\Scripts\python.exe -m pytest -v` | **489 passed** (138 existing Phase 1–2.2 + 351 Phase 2.3) |
| Alembic migration chain (temp SQLite DB) | `alembic upgrade head` → `alembic check` → `alembic downgrade base` | upgrade reached `0003_documents`; `No new upgrade operations detected.`; downgrade to base succeeded |
| Frontend typecheck | `npm run typecheck` | **0 errors** |
| Frontend tests | `npm test` | **48 passed** (8 files: 39 existing + 6 `StudyMaterialsPage` + 3 `AssistantGrounding`) |
| Frontend build | `npm run build` | **Succeeded** (Vite 5.4.21; 2096 modules; same >500 kB chunk-size warning) |
| Real server boot | `uvicorn app.main:app --port 8010` + HTTP probes | `/health` 200 `{"status":"ok","database":"connected","auth_configured":false,"ai_configured":false}`; `/openapi.json` lists all `/api/v1/documents…` routes and `/api/v1/documents/qa`; unauthenticated `/api/v1/documents`, `/api/v1/documents/qa`, `/api/v1/assistant/conversations` all return **401** |
| Config audit | `Get-ChildItem -Force -Filter ".env*"` in `backend/` | Only `.env.example` exists; no real `.env` or secret |
| Cleanup | removed `backend/brainbridge_dev.db` and test storage artifact after probes | confirmed absent |

**Not verified live (honest gaps):** no `GEMINI_API_KEY`, Supabase project, Storage
credentials or PostgreSQL/pgvector instance exists in this workspace. Therefore real
Gemini generation/embedding calls, Supabase Storage REST uploads, PostgreSQL `<=>`
vector SQL, `0003_documents_rls.sql` execution, and the PostgreSQL migration path were
**not** run. Backend tests use fake providers/storage and record generated SQL; the
migration chain above ran on SQLite, which does not validate pgvector.

## Verification actually run (Phase 2.2)

| Check | Command | Result |
|---|---|---|
| Dependency consistency | `backend\.venv\Scripts\python.exe -m pip check` | `No broken requirements found.` |
| Backend tests | `backend\.venv\Scripts\python.exe -m pytest -v` | **138 passed** (30 Phase 1 + 52 Phase 2.1 + 56 Phase 2.2) |
| Assistant tests only | `... -m pytest tests/test_assistant.py -q` | **56 passed** |
| Alembic migration (temp SQLite DB) | `alembic upgrade head` → `alembic check` → `alembic downgrade base` | upgrade reached `0002_assistant`; `No new upgrade operations detected.`; downgrade to base succeeded |
| Frontend typecheck | `npm run typecheck` | **0 errors** |
| Frontend tests | `npm test` | **39 passed** (6 files: 33 existing + 6 new `AssistantPage` tests) |
| Frontend build | `npm run build` | **Succeeded** (Vite 5.4.21; same >500 kB chunk warning as Phase 1) |
| Real server boot | `uvicorn app.main:app` + HTTP probes | `/health` 200 with `ai_configured: false`; `/api/v1/profile`, `/api/v1/dashboard`, `/api/v1/ai/status`, `/api/v1/assistant/conversations` return 401 without a token; `/openapi.json` lists `/api/v1/assistant/conversations`, `/api/v1/assistant/conversations/{conversation_id}` and `/api/v1/assistant/conversations/{conversation_id}/messages` |

## Verification actually run (Phase 2.1 — previously)

| Check | Command | Result |
|---|---|---|
| Dependency consistency | `pip check` | `No broken requirements found.` |
| Backend tests (Phase 1 + 2.1) | `backend\.venv\Scripts\python.exe -m pytest -v` | **82 passed** (30 existing + 52 new) |
| Frontend typecheck / tests / build | `npm run typecheck`, `npm test`, `npm run build` | 0 errors / **33 passed** / succeeded |
| Real server boot | `uvicorn app.main:app` + HTTP probes | `/health` 200 `ai_configured: false`; protected routes 401; `/api/v1/ai/status` in OpenAPI |
| Config file audit | `Get-ChildItem -Filter ".env*"` | Only `.env.example` exists; no real `.env` or secret |

## Previous verification (Phase 1)

| Check | Result |
|---|---|
| Backend pytest | 30 passed |
| Alembic upgrade + `alembic check` | head reached, no drift |
| Frontend typecheck / tests / build | 0 errors / 33 passed / succeeded |

## External credentials required

| Variable(s) | Service | Needed for |
|---|---|---|
| `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` | Supabase | Sign-in (frontend) |
| `DATABASE_URL`, `SUPABASE_JWT_SECRET` or `SUPABASE_URL` | Supabase | Persistence / token verification |
| `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_STORAGE_BUCKET` (private bucket, e.g. `study-materials`) | Supabase Storage | Private document upload/download/delete (server-side only) |
| `GEMINI_API_KEY` (+ optional `GEMINI_MODEL`, `AI_TIMEOUT_SECONDS`) | Google Gemini | Assistant replies, summaries, flashcards, practice questions |
| `GEMINI_API_KEY` + `EMBEDDING_MODEL`, `EMBEDDING_DIMENSION`, `EMBEDDING_BATCH_SIZE` | Google Gemini embeddings | Document indexing and grounded Q&A (same key as above) |
| `YOUTUBE_API_KEY` | YouTube Data API v3 | Video discovery/detail/saved videos and `all`/`videos` recommendations (required; `503 youtube_not_configured` without it) |
| `GOOGLE_BOOKS_API_KEY` (optional) | Google Books | Project quota for book search/detail; unauthenticated works at a lower quota; Open Library needs no key |

Optional tuning variables: `RAG_TOP_K`, `RAG_SIMILARITY_THRESHOLD`, `RAG_MAX_CONTEXT_CHARS`,
`DOCUMENT_MAX_SIZE_MB`, `DOCUMENT_CHUNK_SIZE`, `DOCUMENT_CHUNK_OVERLAP`,
`SUMMARY_SEGMENT_CHARS`, `SUMMARY_MAX_SEGMENTS`, `RESOURCE_HTTP_TIMEOUT_SECONDS`
(see `backend/.env.example`).

`GEMINI_API_KEY`, `GOOGLE_BOOKS_API_KEY`, `YOUTUBE_API_KEY`,
`SUPABASE_SERVICE_ROLE_KEY`, the JWT secret and `DATABASE_URL` exist only in the backend
environment. The frontend never receives them, and neither `/health` nor
`/api/v1/ai/status` exposes keys. Phases 4–5 require **no new environment variables**:
assessments reuse `GEMINI_API_KEY`, `GEMINI_MODEL` and `AI_TIMEOUT_SECONDS`.

To use documents, grounded answers, assessments and gamification against a real Supabase
project:
1. Enable the `vector` (pgvector) extension.
2. Create the private Storage bucket `study-materials` (or set `SUPABASE_STORAGE_BUCKET`).
3. Run `alembic upgrade head` against `DATABASE_URL` (reaches
   `0005_assessments_gamification`).
4. Run `0001_profiles_rls.sql`, `0002_assistant_rls.sql`, `0003_documents_rls.sql`,
   `0004_resources_rls.sql` and `0005_assessments_gamification_rls.sql` in the Supabase
   SQL editor.
5. Set `GEMINI_API_KEY` for assessment generation/grading/explanations, assistant replies
   and study material; optionally set `GOOGLE_BOOKS_API_KEY` and `YOUTUBE_API_KEY` for
   resource discovery.

## Next recommended step

Phases 1–6 are implemented (APIs, persistence, migrations, frontend workspaces,
deterministic/evidence-based personalization, and Phase 6 hardening). Live Gemini
(`gemini-3.5-flash-lite` + `gemini-embedding-001`), YouTube Data API v3, Open Library and
the Google Books → Open Library fallback were verified with local credentials using a
disposable in-memory SQLite database; direct Google Books remains upstream-blocked
(403/429). Remaining work is live database/storage verification and deployment:
1. Supply `DATABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` in a safe environment; apply
   Alembic migrations `0001`–`0005` to the confirmed PostgreSQL/Supabase target and run
   two-user RLS/Storage checks plus live auth/session-expiry checks.
2. Run a real-device responsive/accessibility audit, authenticated browser E2E, and a
   human-reviewed grading-quality sample with real users.
3. Commit/push the prepared changes once approved, deploy the backend on Render using
   `render.yaml` (after migrations) and the frontend on Vercel with
   `frontend/vercel.json`; complete post-deploy checks and the remaining unchecked items
   in `docs/PRODUCTION_READINESS.md` (backup/restore drill, monitoring).
4. Remaining future hardening: streaming replies, OCR for scanned PDFs, external worker
   queue for document processing, Redis/edge-backed rate limiting for multi-instance
   deployments, Open Library exact pagination/semantic signals, and post-release full
   Tamil UI localization.

## Phase 6 — Integration, security, accessibility and deployment-readiness review (done)

**Changes**
- **JWT issuer validation**: `SUPABASE_JWT_ISSUER` setting/config plus derivation from
  `SUPABASE_URL` (`<url>/auth/v1`); `iss` is verified when configured/derived.
- **CORS**: `allow_credentials=False` (Bearer-token auth only; no cookies).
- **Request-size cap**: new `backend/app/core/request_size.py` ASGI middleware rejects
  oversized `Content-Length` and chunked bodies with safe `413 request_too_large`;
  upload-specific validation remains.
- **Production docs**: `/docs` and `/openapi.json` disabled when
  `ENVIRONMENT=production` unless `PUBLIC_API_DOCS=true`; `/` reports `docs: null`.
- **Rate limiter**: stale client buckets pruned periodically; single-instance limitation
  documented.
- **Document processing**: re-verifies `storage_path` matches owner + document id before
  download; tampered paths fail `invalid_document` without reading foreign objects.
- **RLS migrations**: `0001`–`0005` now grant authenticated clients owner-scoped
  `SELECT` only; all Phase 1–5 direct client writes denied (backend service writes);
  Storage bucket stays private with owner-folder read-only; old owner-write policies are
  dropped for re-runs/upgrades. The new-user profile trigger remains security-definer so
  provisioning still works without a client insert policy. `0004`/`0005` comments and
  `README`/`ARCHITECTURE` updated to match.
- **Frontend code splitting**: `AppRoutes.tsx` lazy-loads all protected pages with
  `Suspense`; `AppLayout.tsx` wraps `<Outlet/>` in `Suspense`; `vite.config.ts` adds
  vendor manual chunks (React, Supabase, Query, router, icons, motion, charts).
  Main JS chunk reduced from ~983 kB to ~144 kB; largest chunk ~233 kB; the >500 kB
  build warning is gone.
- **Accessibility**: shared `frontend/src/hooks/useFocusTrap.ts` for mobile navigation,
  assistant conversation drawer, assessment submit confirmation and document delete
  confirmation; Framer Motion drawer transitions respect `useReducedMotion`.
- **Tests added**: JWT issuer derivation/explicit override; CORS credentials check;
  oversized `Content-Length` and chunked request-body `413`; production docs hidden/opt-in;
  tampered storage path rejection. Testing Library async timeout set to 3s for lazy-loaded
  route imports.
- **Deployment assets/docs (no deployment performed)**: `render.yaml`,
  `frontend/vercel.json`, `frontend/netlify.toml`, `docs/DEPLOYMENT.md`,
  `docs/PRODUCTION_READINESS.md`, `docs/PHASE6_RELEASE_SUMMARY.md`; updated
  `README.md`, `docs/ARCHITECTURE.md`, `docs/IMPLEMENTATION_PLAN.md` and this file.

**Verification actually run**
| Check | Command | Result |
|---|---|---|
| Backend tests | `.\.venv\Scripts\python.exe -m pytest -q` | **672 passed** (after live-verification hardening/fixes) |
| Live AI/resources verification (in-memory SQLite + real settings) | disposable probe against Gemini, YouTube Data API v3, Google Books/Open Library fallback | Gemini `gemini-3.5-flash-lite` + `gemini-embedding-001` assistant/structured/grounded/summary/flashcards/practice/assessment/grading/explanations OK; YouTube search/detail/save/recommendations OK; Google Books → Open Library fallback OK with `fallback_from=google_books` / `fallback_reason=authentication_failed`; direct Google Books blocked upstream (403 key / 429 no key) |
| Supabase reachability | JWKS + auth settings endpoints with project URL/publishable key | JWKS 200 (EC key), auth settings 200; backend/frontend project hosts match; no forbidden frontend keys |
| PostgreSQL DDL offline | `alembic upgrade head --sql` against a fake `postgresql+psycopg://` URL | 22 app tables, 28 indexes, `vector(768)`, JSON columns, `CREATE EXTENSION IF NOT EXISTS vector`, no SQLite artifacts |
| Dependency consistency | `.\.venv\Scripts\python.exe -m pip check` | `No broken requirements found.` |
| Alembic chain (isolated temp SQLite DB) | `alembic upgrade head` → `alembic check` → `alembic downgrade base` | Reached `0005_assessments_gamification`; `No new upgrade operations detected.`; downgrade to base succeeded |
| Frontend typecheck | `npm run typecheck` | **0 errors** |
| Frontend tests | `npm test` | **151 passed / 21 files** |
| Frontend production build | `npm run build` | Succeeded; largest chunk `vendor-supabase` ~233 kB; no >500 kB warning |
| Secrets/artifacts audit | `git status`, tracked-file/ignored-file checks | No `.env`, DB, `dist/`, `node_modules/` or real keys tracked; only `.env.example` placeholders |

**Not verified here (missing credentials/browser environment)**
- Live PostgreSQL/Supabase execution of Alembic migrations (`pgvector`, constraints,
  indexes, rollback on separate test DB) and two-user RLS execution for all Phase 1–5
  tables/Storage; `DATABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` are absent and the
  private Storage bucket is not confirmed.
- Live Supabase Auth sign-in/session-expiry with a real user token (JWKS/auth settings
  reachability was verified).
- Human-reviewed grading-quality cases; live provider failure-mode drills.
- Real browser authenticated E2E, responsive/theme/keyboard/screen-reader checks, and
  actual Vercel/Netlify/Render/Railway deployment. Direct Google Books success remains
  upstream-blocked (403 key / 429 no key), while the Open Library fallback is verified.

Release status: **Production configuration prepared — deployment, Supabase
PostgreSQL/RLS/Storage and browser E2E pending**.
