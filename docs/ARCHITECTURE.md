# BrainBridge — Architecture

## Overview

```
┌──────────────────────────┐        ┌───────────────────────────┐
│  Browser (React SPA)     │        │  FastAPI (Python 3.12)    │
│                          │        │                           │
│  React 18 + Vite         │ HTTPS  │  /api/v1/*                │
│  TanStack Query          │───────▶│  JWT verification         │
│  Supabase JS (auth only) │ Bearer │  SQLAlchemy 2.0           │
│                          │  JWT   │  Services / repositories  │
└───────────┬──────────────┘        └─────────────┬─────────────┘
            │                                     │
            │ sign-in / sign-up / reset           │ SQL (psycopg)
            ▼                                     ▼
┌───────────────────────────────────────────────────────────────┐
│  Supabase                                                     │
│  ├── Auth (email + password, JWT issuance)                    │
│  ├── PostgreSQL (profiles, interests, …; Row Level Security)  │
│  └── Storage (private document bucket, Phase 2.3)             │
└───────────────────────────────────────────────────────────────┘
```

External AI and content providers are called **only** from the backend:

```
FastAPI service layer ──▶ AIProvider (app/services/ai)
                          └── GeminiProvider ──▶ Google Gemini API via google-genai (Phase 2.1+)
                      ──▶ EmbeddingProvider (app/services/embeddings)
                          └── GeminiEmbeddingProvider ──▶ Google Gemini embeddings (Phase 2.3)
                      ──▶ DocumentStorage (app/services/storage)
                          ├── SupabaseDocumentStorage ──▶ private Supabase Storage bucket (Phase 2.3)
                          └── LocalDocumentStorage ──▶ git-ignored backend/storage (dev/test only)
                      ──▶ BookProvider (app/services/resources, Phase 3.1)
                          ├── GoogleBooksProvider ──▶ Google Books API v1 (optional key)
                          └── OpenLibraryProvider ──▶ Open Library API (no key)
                      ──▶ VideoProvider (app/services/resources, Phase 3.1)
                          └── YouTubeProvider ──▶ official YouTube Data API v3 (YOUTUBE_API_KEY)
```

## Authentication and authorization

1. The SPA signs the student in with **Supabase Auth** (`@supabase/supabase-js`). Supabase
   returns a JWT access token and a refresh token. The SDK persists the session in
   `localStorage` and refreshes it automatically.
2. Every backend call sends `Authorization: Bearer <access_token>`.
3. `app/core/security.py` verifies the token:
   - **HS256** using `SUPABASE_JWT_SECRET` (legacy Supabase projects), or
   - **RS256 / ES256** using the project JWKS at
     `<SUPABASE_URL>/auth/v1/.well-known/jwks.json` (new projects).
   Signature, expiry, `aud` (`authenticated`) and (when configured or derived from
   `SUPABASE_URL`) `iss` are all checked.
4. `get_current_user` turns verified claims into an `AuthenticatedUser(id, email, role)`.
5. `get_current_profile` loads the student's `profiles` row, provisioning it on first
   authenticated request (`ON CONFLICT DO NOTHING` semantics). This makes the system work
   with or without the Supabase `handle_new_user` trigger.
6. **Every** query for student-owned data filters on `profiles.user_id == user.id`. There is no
   endpoint that accepts a user id from the client.

Defence in depth: the Supabase SQL migrations also enable RLS on `profiles`,
`student_interests`, `conversations`, `messages`, `documents`, `document_chunks`,
`document_summaries`, `flashcards`, `practice_questions`, `saved_books`, `saved_videos`,
`resource_history`, `assessments`, `assessment_questions`, `assessment_attempts`,
`attempt_answers`, `achievement_definitions`, `student_achievements`, `xp_transactions`,
`learning_activities`, `study_plans`, `study_plan_items`, and the private
`study-materials` Storage bucket objects, so that even a leaked anon key cannot read
another student's rows or files. The backend connects with a database role that bypasses
RLS by design; application-level scoping is therefore mandatory and is covered by tests.
RLS policies scope every row to its owner through `profiles.user_id = auth.uid()`:
authenticated clients have owner-scoped **read-only** access on every Phase 1–5 table
(profiles/interests, assistant conversations/messages, documents and study material,
saved resources/history, assessments/attempts/XP/activities/achievements/study plans);
the achievement catalogue is read-only for authenticated users, and direct client writes
are denied because every mutation happens through the backend service. The new-user
trigger runs as a security-definer function so profile provisioning does not require a
client insert policy. Storage objects are only accessed server-side with the service-role
key; storage paths and signed URLs are never returned to the browser.

For assistant and document resources the service resolves rows by `(id, profile_id)` (or
joins through the owning document/profile) in one query. A missing resource and another
student's resource both return `404` with the same error code, so the API never reveals
whether a foreign id exists.

## Backend structure

```
backend/
  app/
    main.py                 application factory, middleware, exception handlers
    api/
      deps.py               auth + profile dependencies
      v1/
        router.py           aggregates route modules
        routes/health.py
        routes/profile.py
        routes/dashboard.py
        routes/ai.py          GET /ai/status
        routes/assistant.py   conversations + messages endpoints
        routes/documents.py   documents, Q&A, summaries, flashcards, practice endpoints
        routes/resources.py   books, videos, saved resources, history, recommendations
        routes/assessments.py assessments, attempts, submission, results, explanations
        routes/gamification.py XP/level/streak/badge dashboard, ledger, activity
        routes/personalization.py learning insights and weekly study plan
    core/
      config.py             pydantic-settings, cached
      security.py           JWT verification
      errors.py             AppError hierarchy + handlers (409/422 domain errors)
      logging.py            request-id logging
      rate_limit.py         in-process sliding window limiter
    models/                 SQLAlchemy 2.0 declarative models (profile, assistant,
                            document, resource, assessment, gamification)
    schemas/                Pydantic request/response models (ai, assistant, documents,
                            study, resources, assessment, gamification, personalization, common)
    services/               business logic (profile, dashboard, assistant_service,
                            assistant_prompt)
    services/ai/            AIProvider interface, GeminiProvider, provider factory
    services/embeddings/    EmbeddingProvider interface, GeminiEmbeddingProvider, factory
    services/storage/       DocumentStorage interface, SupabaseDocumentStorage,
                            LocalDocumentStorage, factory
    services/documents/     validation, extraction, chunking, processor, service, rag,
                            rag_prompt, qa
    services/study/         grounding, prompts, summaries, flashcards, practice
    services/resources/     BookProvider/VideoProvider interfaces, GoogleBooksProvider,
                            OpenLibraryProvider, YouTubeProvider, factories, ResourceService
    services/assessments/   generation, grading, attempts, results, mistake explanations
    services/gamification/  rules (XP/levels/achievements), ledgers, streaks, dashboard
    services/personalization/ insights (topics, mistakes, trend, recommendations), weekly plans
    database/               engine, session, Base
  alembic/                  migration environment
  supabase/migrations/      RLS policies, triggers, pgvector (applied via SQL editor)
  tests/
```

Route handlers validate input and delegate to services. Services own transactions and return
domain objects. Schemas are never used as database models.

## AI provider layer (Phase 2.1)

```
routes ──▶ Feature services (Phase 2.2+) ──▶ AIProvider (abstract)  ◀── factory reads Settings
                 │                               ▲
                 │                               │
        AssistantService                GeminiProvider
        (Phase 2.2)                     wraps google-genai Client (server-side key only)
```

- **`app/schemas/ai.py`** — provider-independent contract:
  - `AIRequest`: 1–50 `AIMessage` turns (must end with a `user` turn), optional
    `system_instruction`, `temperature` 0–2, `max_output_tokens` 1–8192. Unknown fields
    are forbidden and message content is trimmed/non-blank.
  - `AIResponse`: `text`, `provider`, `model`, optional `usage` (`AIUsage`: prompt /
    completion / total tokens), optional `finish_reason`.
  - `AIStructuredResponse[T]`: validated `data` plus the raw `response` metadata.
  - `AIStatusOut`: non-secret provider status for `GET /api/v1/ai/status`.
- **`app/services/ai/base.py::AIProvider`** — abstract `generate(request)` and
  `generate_structured(request, schema)` plus a `model` property. Feature code depends
  only on this interface.
- **`app/services/ai/gemini_provider.py::GeminiProvider`** — uses the official
  `google-genai` SDK (`client.models.generate_content`). Maps `assistant` → Gemini
  `model` roles. For structured output it sets `response_mime_type="application/json"`,
  appends a JSON-only rule to the system instruction, passes the Pydantic schema as
  `response_schema`, strips optional markdown fences, and finally re-validates the text
  with `schema.model_validate_json`. Timeout is configured on the SDK HTTP options
  (`AI_TIMEOUT_SECONDS`).
- **`app/services/ai/factory.py`** — `create_ai_provider(settings)` validates
  `AI_PROVIDER` and `GEMINI_API_KEY`, raising `AIProviderNotConfiguredError` (503) or
  `ConfigurationError` when unusable. `describe_ai_configuration` returns only
  non-secret fields. Exposed to routes via `app/api/deps.py::get_ai_provider`
  (`AIProviderDep`).
- **`app/services/embeddings/`** (Phase 2.3) — parallel `EmbeddingProvider` abstraction
  (`base.py`) and `GeminiEmbeddingProvider` (`gemini_embedding.py`) using the official
  `google-genai` SDK's `embed_content` in batches with the configured output dimension
  (`EMBEDDING_MODEL`, default `gemini-embedding-001`; `EMBEDDING_DIMENSION`, default 768).
  Responses are validated for count, dimension and finite numeric values. The factory
  raises `EmbeddingProviderNotConfiguredError` (503 `embeddings_not_configured`) when
  unavailable, exposed as `get_optional_embedding_provider` / `EmbeddingProviderDep`.
  Embeddings reuse `GEMINI_API_KEY`; no separate key exists.

### AI error mapping

All provider failures become `AppError` subclasses handled by the existing error
envelope. Raw provider payloads, prompts, and credentials are never returned or logged.

| Condition | Exception | HTTP | `error.code` |
|---|---|---|---|
| No `GEMINI_API_KEY` / unsupported provider | `AIProviderNotConfiguredError` / `ConfigurationError` | 503 | `ai_not_configured` / `configuration_required` |
| Gemini 400/404 (bad model, rejected prompt) | `AIProviderUnavailableError` | 502 | `ai_unavailable` |
| Gemini 401/403 (bad key) | `AIProviderAuthenticationError` | 503 | `ai_authentication_failed` |
| Gemini 429 | `AIProviderRateLimitError` | 429 | `ai_rate_limited` |
| Gemini 5xx, transport error, unexpected SDK error | `AIProviderUnavailableError` | 502 | `ai_unavailable` |
| HTTP timeout / Gemini 408, 504 | `AIProviderTimeoutError` | 504 | `ai_timeout` |
| Empty/blocked output, malformed JSON, schema mismatch | `AIInvalidResponseError` | 502 | `ai_invalid_response` |

Adding another provider means implementing `AIProvider`, adding it to
`SUPPORTED_PROVIDERS`, and branching in `create_ai_provider`; no route or feature
service changes are needed.

## AI Assistant (Phase 2.2)

```
AssistantPage (React)
   │  TanStack Query + typed API client (Bearer JWT)
   ▼
/api/v1/assistant/*  ──▶  AssistantService  ──▶  AIProviderDep.generate(AIRequest)
                              │                        │
                              ▼                        ▼
                     conversations / messages   GeminiProvider (or fake in tests)
                     (profile-scoped)
```

### Endpoints

| Method | Path | Success | Notes |
|---|---|---|---|
| `POST` | `/api/v1/assistant/conversations` | 201 `ConversationOut` | Optional `title`, `language`; language defaults to `profile.preferred_language` |
| `GET` | `/api/v1/assistant/conversations` | 200 `ConversationOut[]` | Caller's conversations only, `updated_at` descending |
| `GET` | `/api/v1/assistant/conversations/{id}` | 200 `ConversationDetailOut` | Messages ordered by `position` |
| `PATCH` | `/api/v1/assistant/conversations/{id}` | 200 `ConversationOut` | `title` and/or `language`; at least one non-null field |
| `DELETE` | `/api/v1/assistant/conversations/{id}` | 204 | Messages deleted explicitly before the conversation (children first, independent of FK pragma settings) |
| `POST` | `/api/v1/assistant/conversations/{id}/messages` | 200 `SendMessageResponse` | `{ conversation, user_message, assistant_message }` |

### Send-message transaction

1. Load the conversation scoped by `profile_id`; missing/foreign → 404
   `conversation_not_found`.
2. Build the bounded transcript: newest stored turns first, stopping at the first turn
   that would exceed **20 messages** (including the new one) or **24,000 characters**
   (including the new message), then drop a leading assistant turn so the transcript starts
   with a student turn.
3. Build the system prompt from the real profile (programme, year, semester, academic
   level, learning style, interests) plus the conversation's response-language rule
   (`en` English or `ta` Tamil) and tutoring rules.
4. Call `AIProviderDep.generate(AIRequest(...))` with `temperature=0.4` and
   `max_output_tokens=2048`. Any `AIProvider*` error propagates to the standard error
   handler **before any database write** — no user message, no assistant message, no title
   change.
5. Only after a non-empty reply: in one transaction insert the user message at
   `position = max + 1`, the assistant message at `max + 2` (with provider, model, and
   token usage), auto-title the conversation if it is still `"New conversation"` (first
   message only, 60 chars + `…`), and touch `updated_at`.
6. A concurrent exchange that grabbed the same positions triggers the unique constraint
   `(conversation_id, position)`; the service re-reads and retries once with fresh
   positions, then returns `409 conflict` if still contended.

### Rate limiting

| Action | Limit | Scope |
|---|---|---|
| Send message | 20 / minute | per authenticated student (`assistant-message:{user.id}`) |
| Create conversation | 30 / minute | existing `rate_limit` dependency |
| Update / delete conversation | 60 / minute | existing `rate_limit` dependency |

### Frontend

`AssistantPage` owns the chat workspace. Server state (conversation list, selected
conversation detail, AI status) lives in TanStack Query; the cache is updated from the
server's `SendMessageResponse`, never with locally invented replies. While a send is in
flight, the optimistically shown user bubble is labelled *Sending…* with a typing
indicator. If the request fails, the bubble is marked *Not sent* and an error panel offers
**Retry** (re-sends the same text) or **Edit message**; because the backend stored
nothing, a retry cannot duplicate messages. A `configured: false` AI status disables the
composer, starter prompts, and retry while saved conversations remain browsable. Assistant
text is rendered as React text nodes with a small Markdown subset (fenced code blocks,
headings, lists, bold, inline code) — no `dangerouslySetInnerHTML`.

Phase 2.3 extends the composer with `DocumentPicker`: ready documents are loaded lazily
only when the picker is expanded. The selection is sent as the optional 4th
`documentIds` argument of `sendMessage` only when it differs from what the server already
has stored (`[]` clears grounding, a list replaces it; omitting it keeps the server-side
selection). Replies render verified `citations` as source buttons that navigate to
`/materials` with the cited `documentId` in router state, opening that document's
workspace.

## Study documents, embeddings and grounded study material (Phase 2.3)

```
POST /documents ──▶ validate type/MIME/signature/size ──▶ DocumentStorage.upload(path, bytes)
                         │
                         ▼
                 documents row (status=uploaded → queued)
                         │  FastAPI BackgroundTasks (in-process)
                         ▼
   extracting ──▶ PyMuPDF (PDF) / python-pptx (PPTX) text + page/slide/section metadata
   chunking   ──▶ sentence/paragraph-aware chunks with overlap and source metadata
   embedding  ──▶ GeminiEmbeddingProvider batches ──▶ document_chunks.embedding
   ready      ──▶ processed_at set; any failure → status=failed + safe error, chunks removed
```

- **Storage** — `DocumentStorage` (`app/services/storage/base.py`) exposes
  `upload/download/delete`. Object keys are generated server-side as
  `<sanitized user id>/<document_id>.<pdf|pptx>`; the original filename is display-only
  metadata. `SupabaseDocumentStorage` calls the Storage REST API with the server-side
  service-role key against a private bucket (`SUPABASE_STORAGE_BUCKET`, default
  `study-materials`). `LocalDocumentStorage` writes under git-ignored `backend/storage/`
  for development/tests only; `create_document_storage` raises
  `StorageNotConfiguredError` (503 `storage_not_configured`) in production when Supabase
  Storage is not configured. Deleting a document deletes the stored object and cascades
  chunks and generated study material.
- **Validation and extraction** — `validation.py` checks extension, declared MIME type,
  magic-byte signature and the configurable size limit (`DOCUMENT_MAX_SIZE_MB`, default
  20). Legacy `.ppt`, unsupported/corrupt/encrypted files are rejected with safe error
  codes. `extraction.py` uses PyMuPDF for PDFs and python-pptx for PPTX, preserving page
  or slide numbers and section headings; a PDF with no selectable text fails with
  `document_no_text` explaining that OCR is not implemented. No OCR and no invented text.
- **Chunking** — `chunking.py` builds configurable chunks (`DOCUMENT_CHUNK_SIZE` default
  1500 chars, `DOCUMENT_CHUNK_OVERLAP` default 200) without crossing page/slide boundaries,
  recording `chunk_index`, `page_number`, `slide_number`, `section_title` and `token_count`.
- **Processing** — `processor.py` persists each stage status (`queued`, `extracting`,
  `chunking`, `embedding`, `ready`, `failed`) so clients poll real progress. Retries are
  allowed only for `failed` documents, clear existing chunks first (no duplicates), and
  `ready` is written only after extraction, chunking and embeddings all succeed.
  Processing uses FastAPI `BackgroundTasks` in the API process; production scale-out would
  need an external queue/worker.
- **Retrieval and Q&A** — `rag.py` embeds the question, then retrieves chunks filtered by
  the caller's `profile_id`, `documents.status = 'ready'`, the selected owned document ids
  and non-null embeddings. On PostgreSQL it orders by pgvector cosine distance
  (`embedding <=> :query_vector`) and converts distance to similarity; on SQLite it
  computes cosine similarity in Python. Results are filtered by `RAG_SIMILARITY_THRESHOLD`
  (default 0.3), capped by `RAG_TOP_K` (default 5) and packed within
  `RAG_MAX_CONTEXT_CHARS` (default 8000). `rag_prompt.py` labels each excerpt with its
  canonical `[Document name, Page N]` / `[Presentation name, Slide N]` marker and instructs
  the model to cite only those markers. `extract_citations` validates markers returned by
  the model against the retrieved chunks, drops invented/altered markers, and returns
  verified `citations` and `sources` metadata. `qa.py` orchestrates retrieval → prompt →
  `AIProvider.generate` and is shared by `POST /documents/qa` and grounded assistant
  messages. Embedding/retrieval failures happen before any AI/database write, so failed
  grounded sends store nothing.
- **Grounded assistant messages** — `POST /assistant/conversations/{id}/messages` accepts
  an optional `document_ids` array. Omitted keeps the conversation's stored
  `active_document_ids`; `[]` clears grounding; a non-empty list is validated for
  ownership and `ready` status and replaces the selection. Grounded exchanges persist
  verified `citations` and `sources` on the assistant message. A conversation with no
  selected documents uses the Phase 2.2 general-tutoring path. Missing embeddings
  configuration returns `503 embeddings_not_configured` only for grounded requests; plain
  chat still works when `GEMINI_API_KEY` is set.
- **Study material** — `app/services/study/` generates structured, grounded summaries
  (`short`, `detailed`, `section`, `key_points`, `definitions`, `revision_notes`),
  flashcards and practice questions (`mcq`, `short_answer`, `conceptual`, `revision`) in
  English or Tamil. Long documents use map-reduce over bounded segments, with hierarchical
  condensing when needed; if a document still exceeds `SUMMARY_MAX_SEGMENTS`, generation
  fails honestly (`422 document_too_large_for_summary`) rather than truncating silently.
  Outputs are validated with strict Pydantic schemas, saved, and cached per
  document/type/language (summaries) or deduplicated by normalised question hash
  (flashcards/practice). Practice list/get responses omit `correct_answer` and
  `explanation`; `POST .../practice-questions/submit` auto-grades MCQs, returns correct
  answers/explanations, and marks open-ended answers for self-review with a model answer.
  Generated material carries provider/model provenance and source page/slide numbers where
  the model supplied valid ones.

### Endpoints

All endpoints are under `/api/v1/documents`, require a Supabase Bearer token and are
owner-scoped (foreign ids return `404`). See `backend/app/api/v1/routes/documents.py` for
the authoritative request/response schemas and limits.

| Method | Path | Notes |
|---|---|---|
| `POST` | `/documents` | Multipart `file` (PDF/PPTX) → 201 `DocumentOut`; 20/min per student |
| `GET` | `/documents` | Paginated list (`limit`, `offset`, optional `status`) |
| `GET` | `/documents/{id}` | Metadata |
| `GET` | `/documents/{id}/status` | Processing status for polling |
| `GET` | `/documents/{id}/content` | Paginated extracted chunks with page/slide/section metadata |
| `POST` | `/documents/{id}/retry` | Retry a `failed` document → 202 |
| `DELETE` | `/documents/{id}` | Delete document, stored file and generated material → 204 |
| `POST` | `/documents/qa` | One-off grounded Q&A over one or more owned ready documents |
| `POST`/`GET` | `/documents/{id}/summaries` | Generate/cached summary or list saved summaries |
| `GET`/`DELETE` | `/documents/{id}/summaries/{summary_id}` | Get/delete one saved summary |
| `POST` | `/documents/{id}/summaries/{summary_id}/regenerate` | Regenerate a saved summary |
| `POST`/`GET` | `/documents/{id}/flashcards` | Generate/list grounded flashcards |
| `GET`/`DELETE` | `/documents/{id}/flashcards/{flashcard_id}` | Get/delete one flashcard |
| `POST`/`GET` | `/documents/{id}/practice-questions` | Generate/list practice questions (answers hidden in list) |
| `GET` | `/documents/{id}/practice-questions/{question_id}` | Get one question (answers hidden) |
| `POST` | `/documents/{id}/practice-questions/submit` | Submit answers → auto-graded / self-review results with explanations |

Per-student AI rate limits (in-process sliding window): Q&A 20/min, summary
generation/regeneration 30/min, flashcard generation 15/min, practice generation 15/min;
assistant message sends remain 20/min.

### Frontend

`StudyMaterialsPage` (`/materials`) composes the "My Study Materials" workspace:
`DocumentUploader` (drag-and-drop or file picker, client-side validation, file info and
real XHR upload progress), `DocumentList` (status/type badges, polling while processing,
retry on failure, two-step delete confirmation, status filter, load more) and
`DocumentWorkspace` (stage tracker and tabs for Summary, Key Points, Definitions,
Revision Notes, Flashcards, Practice Questions and Content Preview). Server state lives
in TanStack Query via `useDocuments.ts`; hooks poll `GET /documents/{id}/status` only
while a document is processing and invalidate affected caches after mutations. Flashcard
study mode reveals answers only on request with previous/next and progress; the practice
quiz submits real answers and shows the server-returned auto-graded score and
explanations only after submission. The Assistant's citation source buttons deep-link to
`/materials` with `state.documentId` to open the cited document.

## Books, videos, saved resources and personalization (Phases 3.1–3.3)

```
routes/resources.py
   │  Bearer JWT → profile (CurrentProfile)
   ▼
ResourceService (app/services/resources/service.py)
   ├── BookProvider ── GoogleBooksProvider ──▶ https://www.googleapis.com/books/v1
   │                └─ OpenLibraryProvider  ──▶ https://openlibrary.org
   ├── VideoProvider ─ YouTubeProvider      ──▶ https://www.googleapis.com/youtube/v3
   └── owner-scoped DB writes/reads: saved_books, saved_videos, resource_history
```

All routes require a verified Supabase JWT; identity comes only from the token and every
saved-resource/history query filters by the current student's `profile.id`. The routes are
registered under the existing `/api/v1` router (and therefore also unprefixed, matching
the app's existing mount pattern).

### Provider layer

- `app/services/resources/base.py` defines abstract `BookProvider` (`search(query, limit,
  offset)`, `get(book_id)`) and `VideoProvider` (`search(query, limit, page_token)`,
  `get(video_id)`), plus shared `httpx` helpers that map transport/timeouts and provider
  status codes to safe `AppError`s. Every provider takes an injectable `httpx.Client`,
  which tests replace with `httpx.MockTransport`.
- `GoogleBooksProvider` calls `/books/v1/volumes` (`q`, `startIndex`, `maxResults`) and
  `/books/v1/volumes/{id}`. `GOOGLE_BOOKS_API_KEY` is optional: when set it is sent as the
  `key` query parameter; without it the public unauthenticated endpoint is used at a lower
  quota. Items without an `id` or title are skipped; missing fields remain `null`/`[]`.
  Attribution is `Google Books API`.
- `OpenLibraryProvider` calls `/search.json` (`q`, `page`, `limit`) and
  `/works/{id}.json` or `/books/{id}.json`. Since Open Library search paginates by page,
  the provider derives `page = offset // limit + 1`, requests enough rows for the slice,
  and slices the returned `docs` to the requested offset/limit. Covers are built from real
  `cover_i` / `cover_edition_key` values; provider keys are normalised to `works/...` or
  `books/...` (and path-like ids are rejected). Missing metadata remains `null`/`[]`.
  Attribution is `Open Library API`.
- `YouTubeProvider` uses only the official Data API: `/youtube/v3/search` (`part=snippet`,
  `type=video`, `q`, `maxResults`, optional `pageToken`) followed by `/youtube/v3/videos`
  (`part=snippet,contentDetails`, `id=...`) to obtain ISO-8601 duration and exact metadata.
  `YOUTUBE_API_KEY` is required; the factory raises `VideoProviderNotConfiguredError`
  (`503 youtube_not_configured`) when absent. `next_page_token` is returned for token
  pagination. Videos can be fetched by id with the same `videos.list` call. Attribution is
  `YouTube Data API v3`.
- Provider failures are normalised to app error codes without leaking upstream bodies or
  keys: 404 detail → `404 resource_not_found`; 401/403 → `503
  resource_provider_authentication_failed` unless Google quota reasons (`dailyLimitExceeded`,
  `quotaExceeded`, `rateLimitExceeded`, `userRateLimitExceeded`) or HTTP 429 →
  `429 resource_provider_rate_limited`; 5xx/network/other → `502
  resource_provider_unavailable`; timeout → `504 resource_provider_timeout`; invalid JSON
  or unexpected shape/missing title → `502 resource_provider_invalid_response`. No partial
  fake results are ever returned.

### `ResourceService`

- **Search/detail**: normalises queries (blank → `422 invalid_resource_query`), enforces
  limits (book 1–40, video 1–50, page lists 1–50, recommendations 1–25), calls the provider,
  records a `searched` or `viewed` history row only on success, and returns provider
  attribution plus pagination (`offset`/`next_offset` for books; `page_token`/
  `next_page_token` for videos).
- **Saving**: `save_book`/`save_video` always fetch authoritative metadata from the provider
  by id and persist a snapshot (never client metadata). Duplicate saves per student are
  blocked by a pre-check and a DB unique constraint (`IntegrityError` mapped to `409
  resource_already_saved`); a failed provider lookup stores nothing. Unsaving is scoped by
  `(saved_id, profile.id)`; a missing or foreign id returns the same `404
  saved_resource_not_found`. Saves/unsaves also append history.
- **Combined saved list**: `GET /saved` merges the caller's saved books and videos,
  newest-first by `(created_at, id)`, supports `resource_type` filtering and pagination,
  and serialises items with a `resource_type` discriminator.
- **History**: `searched`, `viewed`, `saved`, `unsaved` entries are written on successful
  corresponding actions; `POST /history` accepts explicit `searched`/`viewed` events after
  validating action-specific fields and provider/resource-type consistency. Listing
  supports `resource_type`/`action` filters and pagination, scoped to the caller.
- **Recommendations** are rule-based and transparent, never based on fabricated history
  or inferred traits. Owner-scoped real signals only (all queries filter by
  `profile.id`):
  1. Activity loading (`_load_activity`): up to 3 newest `saved_books` and 3 newest
     `saved_videos` (metadata topics = title + subjects/description); up to 3 distinct
     recent `searched` queries (explicit search records, not saves/views); up to the 80
     newest `searched`/`viewed` history rows are scanned to collect resolved `viewed`
     resources (max 2 unique books and 2 unique videos), re-fetched from the same
     providers for authoritative title/subjects/description. Viewed resources that are
     already saved are not double-counted; a provider failure while re-fetching a viewed
     resource drops only that signal (never invents metadata or fails the request).
     Activity labels are returned in `activity` and `basis` (`saved: <title>`,
     `searched: <query>`, `viewed: <title>`).
  2. Real `student_interests` for the profile are sorted; up to the first 3 categories
     become provider queries and `basis` entries (`interest: <category>`). If there are
     no interests, a non-empty `profile.programme` is the query
     (`programme: <programme>`). When interests exist, activity labels can append up to
     3 further distinct queries (capped by `MAX_RECOMMENDATION_QUERIES = 3`, so profile
     queries take precedence; when neither profile signal exists, up to 3 activity
     labels become the provider queries).
  3. If there are no profile signals and no activity sources, no provider call is made
     and an empty result with an explanatory `message` is returned. If providers return
     no scored candidates, `message` reports that honestly.
  4. For `media_type=all|books`, the selected book provider (default `google_books`) is
     searched per query; for `all|videos`, YouTube is required (else
     `youtube_not_configured`). Results are deduplicated by `(provider, provider_id)`;
     already-saved resources are excluded.
  5. Each candidate is scored from literal metadata matches. Phase 3.1 weights are
     preserved: interest phrase in title/subjects/description `+1.0`; interest token in
     title `+1.5`, subjects `+1.5`, description `+0.5`, author/publisher/channel
     metadata `+0.25`; programme token in title/subjects `+0.5` or description `+0.25`.
     Phase 3.3 adds bounded activity scoring: activity phrase in title/subjects/
     description `+0.5`, title/subjects tokens `+0.75`, description `+0.25`, author/
     publisher/channel metadata `+0.1`; per-source weights saved `0.8`, searched `0.6`,
     viewed `0.5`; each source contributes at most `1.5` and total activity score is
     capped at `4.0`. Tokens appearing in ≥2 distinct activity sources and found in
     candidate title/subjects add a recurring-topic bonus of `0.3` each (max `0.6`).
     Tokens shorter than 2 characters, common stop words and generic learning words
     (e.g. "guide", "basics", "course") are ignored; matching is case-insensitive on
     word boundaries.
  6. Candidates with non-positive base score are dropped; previously viewed candidates
     take a penalty of up to `1.0` (capped at their base score) so they are not
     re-recommended first. Top-N selection applies a documented diversity penalty of
     `0.35` per overlapping selected title token (max `0.7`, never below 0.01), so
     near-identical topics do not dominate. Tie-breaking is final score, base score,
     then title and provider id.
  7. Returned items carry `score`, `matched_interests`, `matched_terms`, plus additive
     `matched_activity`, `score_breakdown` (`interests`, `programme`, `activity`,
     `recurring_topics`, `viewed_penalty`, `diversity_penalty`), `previously_viewed`
     and a human-readable `reason` listing only matched signals. The recommendation
     request writes no history/saved rows. No mastery, ability or sensitive-trait
     inference is performed.

### Endpoints

| Method | Path (under `/api/v1/resources`) | Notes |
|---|---|---|
| `GET` | `/books/search` | `q`, `provider=google_books\|open_library`, `limit`, `offset`; 60/min per student |
| `GET` | `/books/{provider}/{book_id:path}` | `book_id` may contain `/` for Open Library key paths; 60/min |
| `POST` | `/books/saved` | `{provider?, provider_id}` → 201; duplicate 409; 30/min |
| `DELETE` | `/books/saved/{saved_id}` | 204; missing/foreign 404; 30/min |
| `GET` | `/videos/search` | `q`, `limit`, `page_token`; 60/min; 503 if YouTube unconfigured |
| `GET` | `/videos/{video_id}` | `[A-Za-z0-9_-]{1,64}`; 60/min; records viewed history |
| `POST` | `/videos/saved` | `{video_id}` → 201; duplicate 409; 30/min |
| `DELETE` | `/videos/saved/{saved_id}` | 204; missing/foreign 404; 30/min |
| `GET` | `/saved` | Merged saved books/videos; optional `resource_type`, `limit`, `offset` |
| `GET` | `/recommendations` | `media_type`, `book_provider`, `limit`; 20/min |
| `GET` | `/history` | Optional `resource_type`, `action`, `limit`, `offset` |
| `POST` | `/history` | Explicit `searched`/`viewed` event → 201; 60/min |

Auth/validation errors use the existing error envelope (`401 not_authenticated`,
`422 validation_error` with `fields`); provider errors use the safe codes above.

### Frontend

Phase 3.2 adds the authenticated resource workspace inside `AppLayout` (sidebar, topbar
and mobile nav preserved). All server state lives in TanStack Query; `localStorage` is
never a source of truth for saved resources, history or recommendations.

- **Routes/navigation**: `/books`, `/videos`, `/saved` and `/history` (protected by
  `ProtectedRoute`; unauthenticated visitors redirect to login). Navigation entries were
  renamed to Discover Books, Learn Through Videos, Saved Library and Resource History.
- **Hooks (`hooks/useResources.ts`)**: user-scoped query keys
  (`['resources', userId, ...]`), `resourceRetry` (retries transient failures once, never
  4xx), `useDebouncedValue`, infinite queries for books (offset +
  `next_offset`), videos (`page_token` with repeated/empty-token guards), saved (offset
  from `items.length` vs `total`) and history; detail queries use `staleTime: 0` because
  the GET records a real view; recommendations query caches by media type/provider.
- **Pages**:
  - `BooksPage`: search form (Input + provider Select + submit) plus debounced auto-search
    at ≥2 characters (450 ms); active query is submitted or debounced draft only when they
    match; provider change re-queries from offset 0. Initial state shows intro + real
    recommendations; results show cards with attribution/safe provider links, recommendation
    reasons/activity, loading skeletons, `ResourcePagination` (count, load-more, retry on
    failed next page, end message), empty and error states mapped by
    `resourceErrorTitle`/`resourceErrorMessage` (401 session-expired, 429 rate limit,
    502/503/provider-unavailable, configuration errors).
  - `VideosPage`: same patterns without a provider filter; "Open on YouTube" only when
    `provider === 'youtube'`, a provider id exists and `video_url` is a safe `http(s)` URL.
  - `SavedResourcesPage`: `ResourceTabs` (All/Books/Videos) + saved infinite query,
    type-specific empty states linking to `/books` and `/videos`, unsave removal via
    mutation invalidation, pagination/end state, detail dialogs.
  - `HistoryPage`: resource-type tabs + action Select filter, detail text for each action
    (`searched` query, provider/resource id, time), cleared-filter empty state, offset
    pagination, and details dialog for entries with a valid provider id (unknown titles
    are not fabricated).
- **Components (`components/resources/`)**: `ResourceImage` honest fallback,
  `ResourceSaveButton` (mutation with local override and invalidation of saved,
  recommendations and history caches), cards, `ResourceDetailsDialog` (focus trap, Escape,
  focus restore, scroll lock, card metadata while refreshing, retryable error, and
  invalidation of history/recommendations after a successful detail load),
  `RecommendationsPanel` (renders `basis` signals, `activity` used, `reason`, and a
  previously-viewed badge; links to `/profile` when empty), `ResourceTabs` (keyboard
  arrow/Home/End navigation), `ResourcePagination`, skeletons.
- **Error/loading contract**: initial requests show labeled skeletons/spinners; empty
  datasets show honest empty states; provider failures show retry actions rather than
  placeholder results; pagination stops when the server reports no next page or returns
  an empty/repeated token. UI copy is English-only because no i18n framework exists.

## Assessments, gamification and personalized learning (Phases 4–5)

```
routes/assessments.py ──▶ AssessmentService ──▶ AIProvider.generate_structured (existing Gemini)
     │                         │    │
     │                         │    ├── deterministic objective grading + short-answer AI fallback
     │                         │    └── single transaction: attempt totals + answers
     │                         ▼
     │                   GamificationService ──▶ xp_transactions / learning_activities /
     │                         │                  student_achievements (idempotent keys, unique awards)
     │                         ▼
     │                   AssessmentService ──▶ results, topic performance, rewards
     │
routes/gamification.py ──▶ GamificationService (rules.py: XP, levels, streak, achievements)
routes/personalization.py ──▶ LearningIntelligenceService (deterministic insights/recommendations)
                           └─▶ StudyPlanService (deterministic weekly plan + verified completion)
routes/dashboard.py ──▶ DashboardService (profile/metrics + gamification summary + dashboard insights)
```

### Assessment lifecycle

1. **Generate** — `AssessmentService.generate` validates the request (1–6 topics, 1–15
   questions, optional type subset, difficulty, `en`/`ta`, optional owned `ready`
   document, ≤6,000-char pasted material, at least one topic or document). Grounding
   excerpts come from the owned document's stored chunks only. The prompt instructs the
   existing `AIProvider.generate_structured` call to return a strict `AIQuestionBatch`
   (`extra="forbid"`, bounded strings/options/counts) with an AI-validated explanation
   per question. The service rejects batches whose question count differs from the
   request, types outside the requested subset, duplicate prompts, malformed options or
   answer-option mismatches, and any documented page/slide reference that does not match
   the supplied excerpts. Accepted questions are stored with their source reference
   metadata; AI/schema failures map to the existing safe `ai_*` errors and store nothing.
2. **List/detail** — public schemas (`AssessmentOut`, `AssessmentQuestionPublicOut`,
   `AttemptTakeOut`) omit `correct_answer`, explanations, grading and points data that
   could leak answers.
3. **Start/resume** — `start_attempt` returns the single `in_progress` attempt for that
   assessment or creates one; a submitted attempt is returned as-is so the UI redirects
   to its results. `get_attempt` scopes by `(profile, assessment_id, attempt_id)`.
4. **Submit** — `submit_attempt` validates the attempt is `in_progress`, validates each
   submitted answer against a real question in the assessment (unknown question → `422
   invalid_assessment_answer`), grades on the server, and atomically:
   - claims the attempt with a conditional `UPDATE ... WHERE status='in_progress'`
     (a concurrent/retry submit that loses the claim returns the stored result);
   - upserts the `attempt_answers` rows, totals, points, `needs_review_count`,
     `percentage` (null while anything needs review), completion time and `submitted_at`;
   - appends XP ledger rows (`assessment_completed` +20, `correct_answer` +5 each,
     `perfect_score` +20 when applicable) with unique idempotency keys
     `assessment_attempt:{id}:completion|correct_answers|perfect` so a repeat can never
     double-award;
   - appends one verified `learning_activities` row for the submission day (UTC
     `activity_date`, idempotent on source/attempt);
   - evaluates achievement conditions and inserts any newly earned
     `student_achievements` rows (unique per student/achievement);
   - computes and returns the result payload (including before/after level, XP awarded
     and newly unlocked achievements).
   Any failure rolls the whole transaction back.
5. **Grading rules** — `mcq` (exact single option), `multiple_select` (set equality),
   `true_false` (`True`/`False`): deterministic. `short_answer`: normalized exact match
   (case/whitespace; punctuation-sensitive) first; otherwise structured AI evaluation
   (strict schema: correct, points, feedback, confidence). Low confidence, uncertain
   answers, invalid AI output or an unavailable AI provider mark the answer `needs_review`
   with 0 points and `is_correct=null`; the attempt gets `percentage=null`,
   `needs_review_count>0` and no perfect-score bonus; needs-review answers earn no
   correct-answer XP. Unanswered questions are recorded as unanswered (not incorrect).
6. **Results** — `build_result` requires a submitted owned attempt and returns totals,
   counts, completion time, per-topic performance (only topics with real labels), the
   ordered per-question review (submitted answer, correct answer, explanation, source
   reference/excerpt, grading status/method/feedback) and the reward summary. Topic
   performance and accuracy are visualised in the UI only when `graded >= 3` and accuracy
   is numeric.
7. **Mistake explanation** — `POST .../questions/{question_id}/explain` accepts an empty
   body, verifies the owned submitted attempt and that the question was answered
   incorrectly, and calls the existing `AIProvider.generate_structured` with only the
   stored question, answer key, stored explanation, student answer and bounded source
   excerpt. It returns `{question_id, explanation, next_step, grounded_in_source}` and
   maps AI failures to the existing safe errors. It never changes stored grades or XP.

### Gamification rules (`backend/app/services/gamification/rules.py`)

| Rule | Value |
|---|---|
| XP per completed/submitted assessment | `20` |
| XP per correctly answered question | `5` |
| Perfect-score bonus (100%, no needs-review answers) | `20` |
| Level thresholds | `0, 100, 250, 450, 700, 1000, 1400, 1900, 2500, 3200, 4000, 5000` |
| Level titles | `Curious Starter`, `Focused Learner`, `Consistent Explorer`, `Skilled Thinker`, `Confident Achiever`, `Knowledge Builder`, `Strategic Learner`, `Topic Explorer`, `Mastery Seeker`, `Learning Champion`, `Advanced Scholar`, `BrainBridge Master` |

- **Levels** are computed from total XP in the ledger; `LevelInfoOut` exposes current
  level/title, XP inside the level, next threshold, XP to next level, integer progress
  percent and `is_max_level`.
- **Streaks** are computed from distinct `learning_activities.activity_date` values in
  UTC. Same-day activities count once. The current streak is the trailing consecutive-day
  run ending today or yesterday (otherwise `0`); the best streak is the longest
  consecutive run across all recorded days. The UI labels the last verified activity date
  and notes the UTC rule. Nothing is written for page visits or idle sessions.
- **Achievements** come from the central catalogue and are mirrored into
  `achievement_definitions` with an id, name, description, icon, condition type/value and
  sort order: `first_assessment` (1 assessment), `first_perfect_score` (1 perfect score),
  `five_assessments` (5), `ten_assessments` (10), `three_day_streak` (best streak ≥3),
  `seven_day_streak` (best streak ≥7), `consistent_learner` (≥10 distinct verified
  activity days), `topic_mastery` (≥3 graded answers in a topic at ≥80% accuracy).
  Evaluation happens server-side after verified submissions; locked achievements expose
  `progress_current` / `progress_target` / `progress_percent` computed from real rows.
  `GET /gamification/dashboard` returns earned achievements first (newest unlock first)
  and locked ones with progress; `GET /gamification/xp` and `/activity` are paginated
  histories. No API accepts XP, level, streak or achievement values from a client.

### Personalized learning intelligence

All analysis is deterministic (no AI calls) and reads only the authenticated student's
persisted rows: profile programme/interests, submitted/in-progress attempts, graded
answers, document metadata and practice results where present, verified learning
activities, and genuine resource history. It never invents history, infers mastery from
opening a resource, or makes sensitive-trait claims.

- **Overall** (`OverallPerformanceOut`): total/completed/in-progress attempts, average,
  best and latest percentage over scored attempts, answered/correct/incorrect/
  needs-review counts, answer accuracy, trend and trend delta, and `not_enough_data` when
  fewer than two scored attempts exist or the change is within ±5 points.
- **Topic analysis**: aggregates graded answers per real topic label from submitted
  attempts. A topic is classified only when `graded >= 3`: `strength` at ≥75% accuracy;
  `needs_improvement` when accuracy <60%, `incorrect >= 2` and evidence spans ≥2
  assessments; otherwise `developing`. Each carries an evidence note and assessment
  count. `strengths` and `focus_topics` are derived lists; low-evidence topics stay
  `developing` and are not visualised with an accuracy bar.
- **Repeated mistakes**: topics with ≥2 incorrect answers across ≥2 assessments and
  accuracy <60%, including question types and the last missed timestamp.
- **Weak question types**: per-type accuracy computed only with ≥3 graded answers;
  `needs_improvement` below 60%, `developing` below 75%, otherwise not flagged.
- **Trend points**: the last up to 5 scored submitted attempts (title, percentage,
  submitted time) linked to their results pages.
- **Recommendations** (rule-based, stable ids): first assessment, resume in-progress
  attempt, revisit repeated mistakes (`/assessments?topic=...`), practise a lower-performing
  topic, review relevant uploaded material (`/materials`), explore books/videos for an
  interest (`/books` / `/videos`), continue a streak/routine. Each has kind, title, what,
  why, evidence signals, priority, action label and a real route. `insufficient_data`
  explains which analyses lack enough graded evidence.
- **Study plan**: `StudyPlanService` builds the current UTC week (Monday–Sunday) once;
  calling generate again in the same week returns the stored plan unchanged. Tasks are a
  light set drawn from real signals: revise focus/repeated-mistake topics, take a topic
  assessment, review an uploaded ready document, explore an interest resource, or
  continue a routine; each has priority, target, reason and a completion rule. Only
  assessment tasks with `completion_rule` (`assessment_completed_on_topic` or
  `assessment_completed_any`) support completion; they are auto-completed when a matching
  submitted attempt created after the plan has real answered/graded evidence, and the
  manual complete endpoint verifies the same evidence or returns `409
  verified_activity_required`. Informational review/resource tasks use
  `completion_rule: "none"`, `can_mark_complete: false` and return `409
  plan_completion_not_supported`. Foreign/missing items return `404`; pre-plan attempts
  never verify tasks. No AI is used and no score-improvement guarantee is made.
- **Dashboard extension**: `GET /api/v1/dashboard` adds `gamification` (the compact
  summary; null when no records) and `insights` (overall, strongest topics, topics to
  revisit, repeated-mistakes count, current suggested next activity, recent attempts
  including in-progress ones, insufficient-data notes). `DashboardPage` and
  `ProgressPage` render these real values and honest empty/degraded states; they never
  derive XP or scores in the browser.

### Endpoints

All are under `/api/v1` (also reachable unprefixed through the existing router mount),
require a verified Bearer token and scope every query to the caller's profile; missing
and foreign ids return the same `404`. Rate limits are per student in the in-process
sliding window: assessment generate 10/min, submit 30/min, explain 15/min, plan generate
20/min, plan complete 60/min; list/read endpoints 120/min.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/assessments/dashboard` | Stats, recommended topics, ready documents, recent/in-progress attempts |
| `GET` | `/assessments/history` | Paginated attempt history (`status`, `assessment_id`) |
| `POST` | `/assessments/generate` | AI topic/document-grounded assessment → 201 |
| `GET` | `/assessments` | Paginated owned assessments |
| `GET` | `/assessments/{assessment_id}` | Metadata/questions without answers |
| `POST` | `/assessments/{assessment_id}/attempts` | Start or resume an attempt → 201 |
| `GET` | `/assessments/{assessment_id}/attempts/{attempt_id}` | Attempt questions without answers |
| `POST` | `/assessments/{assessment_id}/attempts/{attempt_id}/submit` | Server-side grading, atomic persistence, idempotent rewards |
| `GET` | `/assessments/{assessment_id}/attempts/{attempt_id}/results` | Result, topic performance, answer review, rewards |
| `POST` | `/assessments/{assessment_id}/attempts/{attempt_id}/questions/{question_id}/explain` | Grounded AI mistake explanation |
| `GET` | `/gamification/dashboard` | Summary, achievements, XP rules, recent ledger/activity, stats |
| `GET` | `/gamification/summary` | Compact XP/level/streak/badge summary |
| `GET` | `/gamification/xp` | Paginated append-only XP ledger |
| `GET` | `/gamification/activity` | Paginated verified learning activity |
| `GET` | `/learning/insights` | Insights and recommendations |
| `GET` | `/study-plan` | Current week's plan or `null` with `can_generate` / note |
| `POST` | `/study-plan/generate` | Create or return this week's plan |
| `POST` | `/study-plan/items/{item_id}/complete` | Verify real activity and mark a supported task complete |

### Frontend

Routes live inside the authenticated `AppLayout` and are driven by typed API methods,
TanStack Query hooks (`useAssessments.ts`, `useGamification.ts`,
`usePersonalization.ts`) and user-scoped query keys; mutations invalidate the related
assessment, gamification, insights, study-plan and dashboard caches after success.

- `AssessmentsPage` — dashboard cards, in-progress resume, recommended topics,
  `AssessmentForm` (accessible labels, client validation, `?topic=` prefill), available
  assessment grid, topic performance bars gated on ≥3 graded answers, and
  `AttemptHistoryPanel` (status filter, pagination, resume/results links).
- `AssessmentTakePage` — overview/start, then the attempt flow: title, instructions,
  question navigator with answered state, progress bar, per-type inputs (radio,
  checkbox, true/false, textarea with character count), previous/next, `localStorage`
  draft (`brainbridge:assessment-draft:{attemptId}`) restored after mount, before-unload
  guard, submit confirmation dialog with focus management/Escape/backdrop cancel, and
  inline submit errors without losing answers. Successful submit clears the draft and
  navigates to results. Already-submitted attempts redirect to results.
- `AssessmentResultsPage` — provisional-score handling for needs-review answers, counts,
  time, rewards/level-up/new achievements with links to `/gamification`, topic bars only
  with enough evidence, full answer review with source references/excerpts and grading
  method, "Explain my mistake" only on incorrect answers (loading/error/retry inline),
  refresh and missing-id/error states.
- `GamificationPage` — XP/level/progress, streak cards, earned vs locked badges
  (`AchievementCard` maps lucide icon names with an `Award` fallback and labelled
  progress bars), XP rules, paginated XP ledger and activity history, honest zero-state
  for new learners.
- `StudyPlanPage` — plan status/generation/errors, progress bar, task list with real
  reasons/targets, "Verify & mark complete" only for supported tasks, suggestion-only
  labels/links for informational tasks, and the insights area (overall performance,
  trend, topic lists, repeated mistakes, question types, insufficient-data notes,
  recommendation cards).
- `DashboardPage` / `ProgressPage` — real assessment performance, recent attempts,
  strengths/topics to revisit, XP/level/streak/badges, study-plan/resource links and
  honest empty/degraded states when data is not yet available.

UI copy is English-only (no frontend i18n framework exists); `en`/`ta` only affects
AI-generated assessment content. All pages use the existing BrainBridge light/dark
tokens (`#F8FAFC`/`#FFFFFF`/`#4F46E5`/`#4338CA`/`#1E293B`/`#64748B`/`#E2E8F0` light;
`#0F172A`/`#1E293B`/`#818CF8`/`#F1F5F9`/`#94A3B8`/`#334155` dark), responsive layouts,
keyboard-operable controls and reduced-motion support.

## Frontend structure

```
frontend/src/
  components/common/        Button, Card, Input, Select, EmptyState, ErrorState, Toast…
  components/layout/        Sidebar, Topbar, MobileNav
  components/dashboard/     dashboard-specific composition
  components/assistant/     ConversationSidebar, MessageBubble, TypingIndicator,
                            DocumentPicker
  components/materials/     DocumentUploader, DocumentList, DocumentWorkspace,
                            SummaryPanel, FlashcardsPanel, PracticeQuizPanel,
                            ContentPreviewPanel
  components/resources/     BookCard, VideoCard, ResourceDetailsDialog, ResourceImage,
                            ResourceSaveButton, ResourcePagination, ResourceTabs,
                            RecommendationsPanel, SavedResourceGrid, skeletons
  components/assessments/   AssessmentForm, AttemptHistoryPanel
  components/gamification/  AchievementCard
  components/learning/      RecommendationCard
  pages/                    one file per route (AssistantPage, StudyMaterialsPage,
                            BooksPage, VideosPage, SavedResourcesPage, HistoryPage,
                            AssessmentsPage, AssessmentTakePage, AssessmentResultsPage,
                            GamificationPage, StudyPlanPage)
  layouts/                  AppLayout (shell), AuthLayout (centred card)
  context/                  AuthContext, ThemeContext, ToastContext
  hooks/                    useProfile, useDashboard, useAssistant, useDocuments,
                            useResources, useAssessments, useGamification,
                            usePersonalization
  services/                 supabase client, typed API client
  routes/                   ProtectedRoute, AppRoutes, navigation config
  types/                    shared API types
  utils/                    validation schemas, formatting, materials/resource/learning helpers
  styles/                   Tailwind entry, CSS design tokens
  test/                     resourceFixtures, learningFixtures (test-only data builders)
```

State ownership:
- **Server state** → TanStack Query (profile, dashboard, AI status, conversations,
  conversation detail, documents, processing status, summaries, flashcards, practice
  questions, book/video search/detail, saved resources, resource history, recommendations,
  assessment dashboard/list/detail/history, attempt taking/results, gamification
  dashboard/XP ledger/activity, learning insights and study plan).
- **Auth session** → `AuthContext` (single Supabase subscription).
- **Theme** → `ThemeContext` + `localStorage`, `class` on `<html>`.
- **Form state** → React Hook Form + Zod (Phase 1 forms); local component state for
  upload/quiz/study interactions, resource search/dialog controls and assessment
  creation/taking. The only assessment `localStorage` entry is a non-authoritative
  in-progress answer draft keyed by attempt id; server state is never derived from it.
  XP, levels, streaks, badges, scores and completions are always rendered from server
  responses, never computed or stored client-side.

## Data model (Phase 1)

### `profiles`

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| user_id | uuid UNIQUE NOT NULL | `auth.users.id`, indexed |
| email | text | |
| full_name | text | |
| academic_level | text | constrained set |
| programme | text | |
| current_year | smallint | 1–6 |
| current_semester | smallint | 1–12 |
| preferred_language | text | `en` \| `ta` |
| learning_style | text | visual / auditory / reading_writing / kinesthetic / mixed |
| onboarding_completed | boolean | set only when the full payload is valid |
| created_at / updated_at | timestamptz | |

### `student_interests`

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| profile_id | uuid FK → profiles.id ON DELETE CASCADE | |
| category | text | one of the nine fixed categories |
| created_at | timestamptz | |

`UNIQUE (profile_id, category)` prevents duplicates.

## Data model (Phase 2.2 — AI Assistant)

### `conversations`

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| profile_id | uuid FK → profiles.id ON DELETE CASCADE | indexed together with `updated_at` (`ix_conversations_profile_updated`) |
| title | varchar(120) NOT NULL | default `"New conversation"`, check `length(title) > 0` |
| language | varchar(8) NOT NULL | `en` \| `ta`, check constraint, default `en` |
| created_at / updated_at | timestamptz NOT NULL | `updated_at` bumped on new messages and edits; list ordering key |

### `messages`

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| conversation_id | uuid FK → conversations.id ON DELETE CASCADE | |
| role | varchar(16) NOT NULL | `user` \| `assistant`, check constraint |
| content | text NOT NULL | check `length(content) > 0` |
| position | integer NOT NULL | 1-based, check `position >= 1`, `UNIQUE (conversation_id, position)` |
| provider / model | varchar | assistant rows only (NULL for user rows) |
| prompt_tokens / completion_tokens / total_tokens | integer | assistant rows only, from `AIResponse.usage` |
| created_at | timestamptz NOT NULL | |

Migration `0002_assistant` creates both tables, constraints, and indexes for PostgreSQL /
SQLite; `backend/supabase/migrations/0002_assistant_rls.sql` enables RLS so students can
read only rows whose conversation belongs to their own `profiles.user_id = auth.uid()`;
direct client writes to `conversations`/`messages` are denied (the backend is the only
writer).

## Data model (Phase 2.3 — Study documents and study material)

Migration `0003_documents` also adds `conversations.active_document_ids` (JSON list of
selected ready document ids, nullable) and `messages.citations` / `messages.sources` (JSON
arrays of verified citation/source metadata, nullable), then creates:

### `documents`

| Column | Type | Notes |
|---|---|---|
| id | varchar(36) PK | UUID |
| profile_id | varchar(36) FK → profiles.id ON DELETE CASCADE | owner; indexed with `created_at` and `status` |
| filename | varchar(255) | sanitised display name only; never used in storage paths |
| file_type | varchar(8) | `pdf` \| `pptx`, check constraint |
| mime_type | varchar(128) | validated content type |
| file_size_bytes | integer | `> 0`, check constraint |
| sha256 | varchar(64) | content hash; `UNIQUE (profile_id, sha256)` for duplicate detection |
| storage_path | varchar(512) | private object key; never returned to clients |
| status | varchar(16) | `uploaded` \| `queued` \| `extracting` \| `chunking` \| `embedding` \| `ready` \| `failed` \| `deleting`, check constraint |
| error_code / error_message | varchar | safe failure details only |
| page_count / slide_count | integer | nullable, `>= 0` |
| chunk_count | integer | `>= 0`, default 0 |
| embedding_model / embedding_dimension | varchar / integer | provenance of stored vectors |
| processed_at | timestamptz | set when ready |
| created_at / updated_at | timestamptz | |

### `document_chunks`

| Column | Type | Notes |
|---|---|---|
| id | varchar(36) PK | |
| document_id | varchar(36) FK → documents.id ON DELETE CASCADE | indexed |
| chunk_index | integer | `>= 0`, `UNIQUE (document_id, chunk_index)` |
| content | text | `length(content) > 0` |
| token_count | integer | `> 0` |
| page_number / slide_number | integer | nullable, `>= 1` |
| section_title | varchar(255) | nullable |
| embedding | `vector(EMBEDDING_DIMENSION)` on PostgreSQL, JSON on SQLite | nullable; dimension from `EMBEDDING_DIMENSION` (default 768). PostgreSQL migration enables the `vector` extension first. |
| created_at | timestamptz | |

### `document_summaries`

| Column | Type | Notes |
|---|---|---|
| id | varchar(36) PK | |
| document_id | varchar(36) FK → documents.id ON DELETE CASCADE | indexed |
| summary_type | varchar(32) | `short` \| `detailed` \| `section` \| `key_points` \| `definitions` \| `revision_notes` |
| language | varchar(8) | `en` \| `ta` |
| content | JSON | schema-validated structured summary payload (shape depends on type) |
| provider / model | varchar | provenance |
| created_at / updated_at | timestamptz | `UNIQUE (document_id, summary_type, language)` |

### `flashcards`

| Column | Type | Notes |
|---|---|---|
| id | varchar(36) PK | |
| document_id | varchar(36) FK → documents.id ON DELETE CASCADE | indexed |
| question / answer | text | non-empty |
| explanation | text | nullable |
| topic | varchar(120) | nullable |
| page_number / slide_number | integer | nullable, `>= 1` |
| language | varchar(8) | `en` \| `ta` |
| provider / model | varchar | provenance |
| dedupe_hash | varchar(64) | `UNIQUE (document_id, dedupe_hash)` prevents duplicates |
| created_at / updated_at | timestamptz | |

### `practice_questions`

| Column | Type | Notes |
|---|---|---|
| id | varchar(36) PK | |
| document_id | varchar(36) FK → documents.id ON DELETE CASCADE | indexed |
| question_type | varchar(16) | `mcq` \| `short_answer` \| `conceptual` \| `revision` |
| question | text | non-empty |
| options | JSON | four option strings for MCQ, NULL for open-ended |
| correct_answer / explanation | text | non-empty; omitted from list/get responses until submit |
| difficulty | varchar(8) | `easy` \| `medium` \| `hard` |
| topic | varchar(120) | nullable |
| page_number / slide_number | integer | nullable, `>= 1` |
| language | varchar(8) | `en` \| `ta` |
| provider / model | varchar | provenance |
| dedupe_hash | varchar(64) | `UNIQUE (document_id, dedupe_hash)` prevents duplicates |
| created_at / updated_at | timestamptz | |

`backend/supabase/migrations/0003_documents_rls.sql` enables RLS on all five tables with
owner-scoped **read-only** policies through `profiles.user_id = auth.uid()` and creates
the private `study-materials` bucket. Storage objects are readable only in the owner's
`<auth.uid()>/...` folder; direct client upload/delete is denied. The backend's
service-role key bypasses RLS, all API queries are profile-scoped, and processing
re-verifies stored paths against the owner/document id (defence in depth). If
`SUPABASE_STORAGE_BUCKET` differs from `study-materials`, update the bucket literal in the
SQL file.

## Data model (Phase 3.1 — Saved resources and history)

Migration `0004_resources` (revision after `0003_documents`) creates three owner-scoped
tables. None of them store API credentials or another student's data.

### `saved_books`

| Column | Type | Notes |
|---|---|---|
| id | varchar(36) PK | UUID |
| profile_id | varchar(36) FK → profiles.id ON DELETE CASCADE | owner |
| provider | varchar(32) NOT NULL | `google_books` \| `open_library`, check constraint |
| provider_id | varchar(255) NOT NULL | provider volume/work key, non-empty check |
| title | varchar(500) NOT NULL | authoritative provider title, non-empty check |
| authors | JSON nullable | list of author names when reported |
| description | text nullable | provider description/summary when reported |
| cover_url | varchar(1024) nullable | real provider cover URL when reported |
| publisher | varchar(255) nullable | |
| published_date | varchar(64) nullable | provider date string (not normalised/invented) |
| isbn_10 / isbn_13 | varchar(20) nullable | |
| language | varchar(16) nullable | |
| subjects | JSON nullable | list of subject/category strings when reported |
| provider_url | varchar(1024) nullable | canonical provider page when reported |
| created_at / updated_at | timestamptz NOT NULL | |

`UNIQUE (profile_id, provider, provider_id)` (`uq_saved_books_profile_provider_resource`)
prevents duplicate saves per student; index `ix_saved_books_profile_created`
(`profile_id`, `created_at`).

### `saved_videos`

| Column | Type | Notes |
|---|---|---|
| id | varchar(36) PK | UUID |
| profile_id | varchar(36) FK → profiles.id ON DELETE CASCADE | owner |
| provider | varchar(32) NOT NULL, default `youtube` | `youtube` check constraint |
| provider_id | varchar(64) NOT NULL | YouTube video id, non-empty check |
| title | varchar(500) NOT NULL | authoritative title, non-empty check |
| description | text nullable | YouTube snippet description when reported |
| channel_id / channel_title | varchar nullable | when reported |
| channel_url / thumbnail_url | varchar(1024) nullable | real YouTube/channel URLs when reported |
| published_at | timestamptz nullable | provider publish time when reported |
| duration_iso8601 / duration_seconds | varchar(32) / integer nullable | duration when reported; seconds `>= 0` check |
| video_url | varchar(1024) NOT NULL | canonical `https://www.youtube.com/watch?v=<id>` |
| created_at / updated_at | timestamptz NOT NULL | |

`UNIQUE (profile_id, provider, provider_id)` (`uq_saved_videos_profile_provider_resource`)
prevents duplicate saves per student; index `ix_saved_videos_profile_created`.

### `resource_history`

| Column | Type | Notes |
|---|---|---|
| id | varchar(36) PK | UUID |
| profile_id | varchar(36) FK → profiles.id ON DELETE CASCADE | owner |
| resource_type | varchar(16) NOT NULL | `book` \| `video`, check constraint |
| provider | varchar(32) NOT NULL | non-empty check; validated per resource type by service |
| provider_id | varchar(255) nullable | required for non-`searched` actions (check constraint) |
| action | varchar(16) NOT NULL | `searched` \| `viewed` \| `saved` \| `unsaved`, check constraint |
| query | varchar(300) nullable | required for `searched` (check constraint) |
| created_at | timestamptz NOT NULL | |

Indexes: `ix_resource_history_profile_created` (`profile_id`, `created_at`),
`ix_resource_history_profile_type` (`profile_id`, `resource_type`), and
`ix_resource_history_profile_resource` (`profile_id`, `provider`, `provider_id`).
`backend/supabase/migrations/0004_resources_rls.sql` enables RLS on all three tables with
owner-scoped **read-only** `for select to authenticated` policies checking that the row's
`profile_id` belongs to `profiles.user_id = auth.uid()`. Direct client writes are denied;
saving and history recording happen only through the backend.

## Data model (Phases 4–5 — Assessments, gamification and study plans)

Migration `0005_assessments_gamification` (revision after `0004_resources`) creates ten
owner-scoped tables. All student-owned tables link to `profiles.id` with
`ON DELETE CASCADE`; timestamps are timezone-aware UTC.

| Table | Purpose / key fields |
|---|---|
| `assessments` | Generated assessment: `profile_id`, `title`, `description`, `instructions`, `source_type` (`ai`/`document`), optional `document_id` (`ON DELETE SET NULL`), optional `programme`, `topics` JSON, `difficulty`, `language` (`en`/`ta`), `question_count`, `provider`/`model`, timestamps. Checks on type/difficulty/language/title/question_count. |
| `assessment_questions` | `assessment_id`, `position` (unique per assessment), `question_type` (`mcq`/`multiple_select`/`true_false`/`short_answer`), `prompt`, `options` JSON (nullable for short answer), `correct_answer` JSON, optional `rubric` JSON, `explanation`, `topic`, `difficulty`, `points >= 1`, `source_reference` JSON (document/page/slide/excerpt metadata or null). |
| `assessment_attempts` | `assessment_id`, `profile_id`, `status` (`in_progress`/`submitted`), `started_at`, `submitted_at`, `total_questions`, `answered_count`, `correct_count`, `incorrect_count`, `unanswered_count`, `needs_review_count`, `score_points`, `max_points`, nullable `percentage`, `completion_time_seconds`, `topic_performance` JSON; indexes for profile/submitted date and profile/assessment/status. The service resumes the existing in-progress attempt before creating another. |
| `attempt_answers` | `attempt_id`, `question_id` (unique per attempt), `position`, `submitted_answer` JSON, `grading_status` (`correct`/`incorrect`/`needs_review`), nullable `is_correct`, `awarded_points`, `grading_method`, `feedback`, timestamps. |
| `achievement_definitions` | Server-owned catalogue mirrored from `rules.py`: `id`, `name`, `description`, `icon`, `condition_type`, `condition_value`, `sort_order`. |
| `student_achievements` | `profile_id`, `achievement_id`, `unlocked_at`; unique `(profile_id, achievement_id)`. |
| `xp_transactions` | Append-only ledger: `profile_id`, `amount > 0`, `event_type`, `source_type`, `source_id`, `idempotency_key` (unique per profile), `description`, `created_at`; indexes by profile/date and source. |
| `learning_activities` | Verified activity: `profile_id`, `activity_type` (`assessment_completed`), UTC `activity_date`, `occurred_at`, `reference_type`, `reference_id`, `idempotency_key` (unique per profile), `details` JSON; index on profile/activity_date. One submission records one activity for its UTC day. |
| `study_plans` | `profile_id`, `week_start` / `week_end` (UTC Monday–Sunday, unique per profile/week), `signals` JSON, `created_at`, `updated_at`. |
| `study_plan_items` | `plan_id`, `position`, `title`, `reason`, optional `topic`, `activity_type` (`assessment`/`review`/`resource`), `priority` (`high`/`medium`/`low`), `target_type`/`target_id`, `completion_rule` (`assessment_completed_on_topic`/`assessment_completed_any`/`none`), `completed_at`, `completion_reference_id`; unique `(plan_id, position)`. The API derives `completed`, `can_mark_complete` and `target_label` from these real fields. |

`backend/supabase/migrations/0005_assessments_gamification_rls.sql` enables RLS on all
ten tables. Every student-owned table is **read-only** for authenticated owners
(`for select` through `profiles.user_id = auth.uid()`); direct client writes to
assessments, questions, attempts, answers, XP transactions, learning activities, earned
achievements, study plans and study-plan items are denied. `achievement_definitions` is
readable by any authenticated user and not client-writable. The backend bypasses RLS by
design and enforces the same scoping in application queries, covered by tests. Older
owner-write policy names are dropped by the re-runnable SQL script.

## Error handling

All failures return a consistent envelope:

```json
{ "error": { "code": "not_authenticated", "message": "Authentication required.", "request_id": "…" } }
```

- `AppError` subclasses map to 4xx/5xx and never leak stack traces.
- Pydantic validation errors are returned as 422 with field-level detail.
- Unhandled exceptions are logged with a request id and returned as a generic 500.

## Configuration states

The product must never pretend an integration works. Each integration has three states:

| State | Backend | Frontend |
|---|---|---|
| Not configured | settings field empty, endpoint returns `503 configuration_required` | dedicated panel explaining which env var is missing |
| Configured, unreachable | upstream error surfaced as `502 upstream_unavailable` | inline error with retry |
| Healthy | real data | real data |

Phase 1 implements this for Supabase auth and the database connection. Phase 2 adds the
same honest states for AI generation (`ai_not_configured`), embeddings
(`embeddings_not_configured` for grounded features; plain chat still works without
embeddings), and private document storage (`storage_not_configured`). Phase 3.1 adds
`youtube_not_configured` (`503`) for all video operations and `all`/`videos`
recommendations when `YOUTUBE_API_KEY` is absent (book endpoints and `books`
recommendations still work), and maps provider failures to `resource_provider_*` error
codes. The frontend shows the server's configuration error and disables or explains the
affected action rather than returning placeholder content.

## Known limitations (Phase 1 + 2.1–3.3)

- Route-level code splitting and vendor chunking are implemented (Phase 6); the main
  bundle is ~144 kB and the former >500 kB chunk warning is gone. Hosting recommendations,
  environment variables and rollback steps are in `docs/DEPLOYMENT.md`; the production
  checklist and remaining external verifications are in `docs/PRODUCTION_READINESS.md`.
- The frontend UI remains **English-only**; `en`/`ta` affects AI-generated content only.
- Phase 6 added JWT issuer validation (`SUPABASE_JWT_ISSUER` or derived from
  `SUPABASE_URL`), credentials-free CORS, an absolute request-body cap with safe `413`
  responses (including chunked bodies), production API-docs hiding
  (`PUBLIC_API_DOCS=false`), stale-bucket pruning in the rate limiter, storage-path
  re-verification in document processing, and read-only client RLS on all Phase 1–5
  tables.
  These were verified by local tests/review. Live Gemini, YouTube/Open Library and
  Google Books → Open Library fallback calls were also verified with local credentials;
  live Supabase/PostgreSQL, RLS/Storage execution and browser E2E checks remain pending
  `DATABASE_URL`, Storage credentials and a browser run.
- The rate limiter is per-process and in-memory; production needs Redis or an edge limiter.
- The SQLite fallback used for local development and tests has no RLS and does not enforce
  foreign keys by default (the assistant service therefore deletes child messages
  explicitly). SQLite stores embeddings as JSON and computes cosine similarity in Python;
  it does not validate pgvector SQL or index behaviour.
- Dashboard metrics are limited to values that can be honestly derived from the profile
  rows (profile completeness, membership age, interest count). No learning metrics are
  shown because no learning data exists yet.
- The AI provider layer was verified both with injected fake SDK clients in tests and
  live with `gemini-3.5-flash-lite` + `gemini-embedding-001` (`gemini-2.5-flash` was
  unavailable to the configured key). For Gemini structured output,
  provider-incompatible JSON-schema constraints are stripped by
  `gemini_response_schema()` before sending; strict local Pydantic validation remains
  authoritative and the SDK's own schema enforcement is a secondary guard.
- Assistant replies are non-streaming: the HTTP request completes only when the full reply
  is ready (bounded by `AI_TIMEOUT_SECONDS`, default 30 s). Conversation history sent to
  the provider is bounded to 20 messages / 24,000 characters; older messages remain
  stored and visible in the UI but are not re-sent. Grounded replies use the conversation
  selection persisted on the server.
- **OCR is not implemented.** Scanned or image-only PDFs (no selectable text layer) fail
  with an honest error; they are never OCR'd or filled with invented text. Legacy `.ppt`
  files are rejected; only `.pptx` is supported. Encrypted/corrupt PDFs and files above
  `DOCUMENT_MAX_SIZE_MB` are rejected with safe errors.
- Document processing runs in-process via FastAPI `BackgroundTasks`; if the process
  restarts mid-processing, a document may remain in an intermediate stage. There is no
  external worker/queue or automatic stale-job recovery yet (a `failed` document can be
  retried manually).
- Embedding dimension is fixed at migration time (`EMBEDDING_DIMENSION`, default 768).
  Changing it later requires a new migration altering `document_chunks.embedding` and
  re-processing existing documents. The pgvector approximate-nearest-neighbour index is
  optional and not created by default (the SQL file contains a commented example).
- Live Gemini calls were verified as described above. Live Supabase Storage calls and
  PostgreSQL/pgvector execution (including RLS SQL and the PostgreSQL migration path)
  were **not** executed in this workspace because `DATABASE_URL` and
  `SUPABASE_SERVICE_ROLE_KEY` are absent and no live Storage bucket is confirmed; tests
  use fakes, PostgreSQL DDL was validated offline via `alembic upgrade head --sql`, and
  the migration chain was checked on SQLite only.
- Summaries/flashcards/practice generation call Gemini non-streaming and are bounded by
  configured segment limits; very large documents may fail with
  `document_too_large_for_summary` rather than being silently truncated.
- **Resource pages are English-only** because no frontend i18n framework exists; the
  Assistant and study-material generation still support English/Tamil replies.
- Live YouTube Data API v3 and Open Library calls (plus the Google Books → Open Library
  fallback) were verified with real backend credentials; direct Google Books remains
  upstream-blocked by a 403 permission failure with the configured key and 429 quota
  exhaustion without it. Provider tests additionally use mocked HTTP transports
  (`httpx.MockTransport`); frontend tests mock the typed API client. Live Google Books
  success and real browser/device responsive/screen-reader passes remain unverified. Open
  Library search pagination is approximated from `offset`/`limit` to page/limit parameters
  and sliced locally; provider ordering/duplicates beyond the requested slice are not
  guaranteed.
- Recommendations remain transparent keyword/activity rules: profile interests/
  programme, saved resources, distinct search queries and viewed resources are ranked by
  literal metadata matches with bounded weights, caps, recurring-topic bonus, viewed
  penalty and diversity penalty. They do **not** use semantic embeddings or collaborative
  signals; a request searches at most 3 distinct queries (profile queries take
  precedence). Repeated identical provider GET requests are served from the shared
  bounded TTL response cache (5-minute TTL), transient GET failures are retried with
  bounded backoff, and quota responses start a per-provider/credential cooldown; errors
  are never cached. Re-fetching viewed-resource metadata for personalization may still
  issue an uncached provider call. A provider failure there silently drops that activity
  signal rather than failing the recommendation request.
- History entries only store resource id/provider/action/query; Resource History cannot
  display a title or link without a valid provider id and does not fabricate metadata.
  Titles for viewed history entries are only shown by opening the real details dialog
  (which fetches the provider and records a new `viewed` event).
- YouTube Data API quota costs are significant: each video search/enrichment costs roughly
  101 quota units, and an `all` recommendations request can consume several hundred units.
  Quota exhaustion is surfaced honestly as `429 resource_provider_rate_limited` and
  triggers the shared per-provider/credential cooldown, with successful responses served
  from the bounded TTL cache; each process has its own in-memory cache/cooldown state.
- The `0004_resources` migration and `0004_resources_rls.sql` were checked on SQLite,
  offline PostgreSQL DDL generation and static review only; execution against a real
  PostgreSQL/Supabase project, RLS policy enforcement and real Supabase session-expiry
  behaviour remain unverified pending `DATABASE_URL` / real user sessions. Live Gemini,
  YouTube and Open Library/fallback provider integration has been verified.
