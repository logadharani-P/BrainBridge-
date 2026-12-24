# BrainBridge

**Your Personal AI Learning Companion** — *Learn Smarter. Understand Deeper.*

BrainBridge is a learning platform for engineering students. Students ask questions, study
their own PDF/PPT material, discover real books and educational videos, take weekly
assessments, and receive explainable recommendations based on their own recorded activity.

> **Status: Phases 1–6 are complete in code and local tests. Live verification has
> succeeded for Gemini (`gemini-3.5-flash-lite`), YouTube Data API v3, Open Library,
> Open Library fallback and Supabase auth/JWKS reachability. Direct Google Books access
> is currently blocked upstream (403/429) and uses the verified Open Library fallback.
> Supabase PostgreSQL/RLS/Storage execution, real-browser authenticated E2E and hosting
> deployment remain pending credentials/approval (see
> [Phase 6](#phase-6--integration-security-and-deployment-readiness)).**
> Phase 2.1 added the AI provider layer (Google Gemini through the official `google-genai`
> SDK); Phase 2.2 added the AI Assistant with saved conversations and English/Tamil replies;
> Phase 2.3 added private study-document upload, text extraction, chunking, Gemini
> embeddings, pgvector retrieval, grounded answers with page/slide citations, summaries,
> flashcards and practice questions. Phase 3 adds authenticated backend APIs for book
> discovery (Google Books + Open Library), official YouTube Data API v3 video discovery,
> saved books/videos, interaction history and transparent rule-based recommendations, with
> Alembic and Supabase RLS migrations and the `/books`, `/videos`, `/saved` and `/history`
> frontend pages. Phase 4 adds real AI-generated assessments (topic- and
> document-grounded), an idempotent server-graded attempt flow, results/review with
> topic performance and optional grounded mistake explanations, and a verified gamification
> system (central XP rules, levels, UTC-day streaks, achievement conditions, append-only XP
> ledger and learning-activity history). Phase 5 adds deterministic, evidence-based
> learning insights and recommendations, lightweight weekly study plans verified against
> real activity, and an expanded Dashboard/Progress view built only from persisted records.
> `/assessments`, `/assessments/:id`, `/assessments/:id/results/:attemptId`,
> `/gamification` and `/study-plan` are live. See
> [`docs/BUILD_STATUS.md`](docs/BUILD_STATUS.md) for exactly what exists and what remains
> unverified without live credentials. Nothing in this repository presents fabricated
> student data, fabricated AI answers, or simulated API responses.

---

## Repository layout

```
BrainBridge/
  frontend/            React 18 + TypeScript + Vite single-page application
  backend/             FastAPI + SQLAlchemy + Alembic API
  docs/                Implementation plan, architecture, build status
  README.md
  .gitignore
```

## Prerequisites

| Tool | Version used | Notes |
|---|---|---|
| Node.js | 24.x | Node 18+ works |
| npm | 11.x | |
| Python | 3.12.x | 3.11+ works |
| git | 2.55.x | |

## What you need to configure

BrainBridge integrates with these external services. **Supabase, Gemini and YouTube
Data API v3 are required for the full product**; Google Books is optional because
unavailable Google Books requests fall back to Open Library, and Open Library needs no
key. Every integration has an honest "configuration required" state in the UI/API when
missing.

| Service | Purpose | Required for |
|---|---|---|
| **Supabase** | PostgreSQL, Auth, private Storage | Sign-in, all persisted data |
| **Google Gemini** | AI assistant, summaries, assessments, embeddings | Phase 2+ |
| **Google Books API** | Book discovery (primary provider; automatic Open Library fallback when unavailable) | Books (`GOOGLE_BOOKS_API_KEY` optional; unauthenticated requests work at a lower quota) |
| **Open Library API** | Alternative and fallback book discovery provider | Books (no key required) |
| **YouTube Data API v3** | Educational video discovery | Videos (`YOUTUBE_API_KEY` required; video endpoints return `503 youtube_not_configured` without it) |

Phase 1 runs with **Supabase only**. Without Supabase credentials the app starts and shows a
configuration screen instead of pretending to authenticate anyone. With Supabase
configured but no `GEMINI_API_KEY`, sign-in and all saved conversations still work; the
assistant explains that AI is not configured and disables sending instead of returning a
fake reply. With no `YOUTUBE_API_KEY`, book discovery and book-only recommendations still
work; all video endpoints and `all`/`videos` recommendations return an honest `503`.

### 1. Supabase setup

1. Create a project at <https://supabase.com>.
2. Project Settings → API: copy the **Project URL** and the **anon public key** into
   `frontend/.env` (`VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`).
3. Project Settings → API: copy the **JWT secret** (legacy projects) or note the JWKS URL
   (new projects) into `backend/.env` as `SUPABASE_JWT_SECRET` or `SUPABASE_JWKS_URL`.
4. Project Settings → Database: copy the **connection string** into `backend/.env` as
   `DATABASE_URL` (use the `postgresql+psycopg://...` form, port 5432 or the pooler).
5. Enable the **pgvector** extension in Database → Extensions (`vector`) (migration
   `0003_documents` also runs `CREATE EXTENSION IF NOT EXISTS vector`, but enabling it in
   the dashboard first is safest). The migration creates the embedding column as
   `vector(EMBEDDING_DIMENSION)` on PostgreSQL; the extension must exist first.
6. Create a **private** Storage bucket named `study-materials` (or set
   `SUPABASE_STORAGE_BUCKET` to your own name). Uploaded PDFs/PPTX files are stored there
   with owner-restricted paths; the bucket must not be public.
7. Create the tables: from `backend/`, with `DATABASE_URL` pointing at the project
   database, run `alembic upgrade head` (migrations `0001_initial`, `0002_assistant`,
   `0003_documents`, `0004_resources` and `0005_assessments_gamification` create all
   Phase 1–5 tables, constraints, indexes and the pgvector embedding column).
8. In the Supabase SQL editor, run the files in `backend/supabase/migrations/` in order:
   - `0001_profiles_rls.sql` — owner-scoped read-only RLS policies for `profiles` /
     `student_interests` and the trigger that provisions a profile for each new auth
     user;
   - `0002_assistant_rls.sql` — read-only owner-scoped RLS policies for
     `conversations` / `messages` (backend is the only writer);
   - `0003_documents_rls.sql` — owner-scoped read-only RLS policies for `documents`,
     `document_chunks`, `document_summaries`, `flashcards`, and `practice_questions`,
     plus private Storage policies for the `study-materials` bucket (defence in depth;
     the FastAPI app is the only writer and scopes every query by the verified user id).
     If you chose a different bucket name, update the bucket id in this SQL file to
     match;
   - `0004_resources_rls.sql` — owner-scoped read-only RLS policies for `saved_books`,
     `saved_videos` and `resource_history` (scoped through
     `profiles.user_id = auth.uid()`);
   - `0005_assessments_gamification_rls.sql` — owner-scoped read-only RLS policies for
     `assessments`, `assessment_questions`, `assessment_attempts`, `attempt_answers`,
     `achievement_definitions`, `student_achievements`, `xp_transactions`,
     `learning_activities`, `study_plans` and `study_plan_items` (clients can read only
     their own rows; direct client writes are denied because grading, rewards and plan
     verification happen server-side; the achievement catalogue is read-only for
     authenticated users). `0001`–`0005` include `drop policy if exists` statements so
     re-running them upgrades older owner-write policies.
9. Authentication → Providers → Email: enable it. Authentication → URL Configuration: add
   `http://localhost:5173/reset-password` as a redirect URL.

### 2. Gemini setup (Phase 2 — AI provider, Assistant, embeddings)

BrainBridge calls Gemini through the official
[`google-genai`](https://pypi.org/project/google-genai/) Python SDK, only from the
backend.

1. Create an API key at <https://aistudio.google.com/apikey>.
2. In `backend/.env` set:

   ```dotenv
   AI_PROVIDER=gemini
   GEMINI_API_KEY=<your-api-key>
   GEMINI_MODEL=gemini-3.5-flash-lite
   AI_TIMEOUT_SECONDS=30

   # Phase 2.3 embeddings + retrieval
   EMBEDDING_MODEL=gemini-embedding-001
   EMBEDDING_DIMENSION=768
   EMBEDDING_BATCH_SIZE=16
   RAG_TOP_K=5
   RAG_SIMILARITY_THRESHOLD=0.3
   RAG_MAX_CONTEXT_CHARS=8000
   ```

3. Restart the backend. Verify the configuration without calling Gemini:

   - Public health: `GET /health` → `ai_configured: true|false`
   - Authenticated status: `GET /api/v1/ai/status` (Bearer token required) →
     `{ provider, model, configured, timeout_seconds }`

**Never** put `GEMINI_API_KEY` in `frontend/.env` or any `VITE_` variable. If the key is
missing, every AI-backed feature returns HTTP `503` with code `ai_not_configured`; no
hardcoded or simulated answer is ever returned. Provider failures map to `429`
(`ai_rate_limited`), `504` (`ai_timeout`), `502` (`ai_unavailable` /
`ai_invalid_response`), or `503` (`ai_authentication_failed` for a rejected key).

The provider layer is isolated behind `app/services/ai/base.py::AIProvider`, so another
provider can be added later without touching feature code. Embeddings have their own
`EmbeddingProvider` abstraction (`app/services/embeddings/base.py`) using the same
`google-genai` SDK and the same `GEMINI_API_KEY`; no separate embedding key is needed.
`EMBEDDING_DIMENSION` must match the pgvector column created by migration `0003`.

### AI Assistant (Phase 2.2)

Open **AI Assistant** in the app to chat with BrainBridge. Each student only ever sees
their own conversations. The assistant page lets you:

- start a new chat, or reopen, rename, and delete saved conversations from the sidebar;
- choose **English** or **Tamil** responses per conversation (new chats default to the
  language saved in your profile);
- see plain-text explanations with light Markdown (code blocks, lists, bold, inline code)
  rendered safely — no raw HTML is injected;
- recover from a failed AI request with **Retry** or **Edit message**. Failed sends are
  never saved and never show a fabricated reply.

Backend endpoints (all require `Authorization: Bearer <supabase access token>`):

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/assistant/conversations` | Create a conversation (optional `title`, `language`) |
| `GET` | `/api/v1/assistant/conversations` | List your conversations, most recently updated first |
| `GET` | `/api/v1/assistant/conversations/{id}` | Fetch one conversation with its ordered messages |
| `PATCH` | `/api/v1/assistant/conversations/{id}` | Rename and/or change the response language |
| `DELETE` | `/api/v1/assistant/conversations/{id}` | Delete the conversation and its messages |
| `POST` | `/api/v1/assistant/conversations/{id}/messages` | Send a message and persist the user + assistant exchange |

How it behaves:

- The system prompt is built from your real profile (programme, year, semester, academic
  level, learning style, interests) and the conversation language. The provider receives
  at most the newest turns fitting within 20 messages and 24,000 characters.
- The AI call happens **before** anything is written. Only a valid reply commits the user
  message and the assistant message together, so failed or timed-out requests leave no
  orphan or misleading rows. Provider errors return the safe codes listed above.
- The first message sets the conversation title (only while it is still the default
  `"New conversation"`).
- Rate limits: 20 message sends per minute per student; conversation creation and
  edits/deletes are also limited. Another student's conversation id returns
  `404 conversation_not_found`, exactly like a missing one.
- If `GEMINI_API_KEY` is missing, `GET /api/v1/ai/status` reports `configured: false`; the
  assistant page shows a configuration banner, disables sending, and still lets you read
  and manage saved conversations.

Assistant replies are general tutoring answers unless you select one or more **ready**
documents in the composer's document picker. With documents selected, replies are grounded
in retrieved excerpts and include verified `[Document name, Page 12]` (PDF) or
`[Presentation name, Slide 8]` (PPTX) citations. Clicking a source opens the document's
workspace. The selection is stored on the conversation, so follow-up messages keep using
the same documents until you change or clear it.

### My Study Materials and grounded answers (Phase 2.3)

Open **My Study Materials** (`/materials`) to upload and study your own files:

- **Supported files**: text-based PDF (`.pdf`, extracted with PyMuPDF) and PowerPoint
  (`.pptx`, extracted with python-pptx). Legacy `.ppt`, scanned/image-only PDFs, encrypted
  PDFs, corrupt files and oversized files are rejected with clear messages. **OCR is not
  implemented**, so image-only PDFs fail honestly rather than inventing text.
- **Upload and storage**: drag-and-drop or choose a file; the browser shows the file name,
  type and size, then real upload progress. Files are stored in the private Supabase
  Storage bucket under owner-scoped, server-generated paths (never the user's filename).
  The backend uses `SUPABASE_SERVICE_ROLE_KEY`; it is never exposed to the frontend. In
  local development without Supabase Storage credentials, a git-ignored local storage
  directory (`backend/storage/`) is used instead; production refuses to start uploads
  without real Storage configuration.
- **Processing**: uploads are processed in the background through explicit statuses
  `uploaded → queued → extracting → chunking → embedding → ready` (or `failed`). The list
  polls until processing finishes. Failed documents show a safe error and can be retried
  without re-uploading. `ready` is set only after text extraction, chunking and embeddings
  all succeed.
- **Document workspace tabs**:
  - **Summary** — short, detailed, or section-wise summaries in English or Tamil.
  - **Key Points**, **Definitions**, **Revision Notes** — saved structured study material
    with page/slide references where available; copy to clipboard, regenerate, or delete.
  - **Flashcards** — generate grounded question/answer cards (optional explanation, topic,
    source page/slide), study one card at a time with reveal, previous/next and progress,
    and delete cards. Duplicate questions are skipped.
  - **Practice Questions** — generate multiple-choice, short-answer, conceptual or revision
    questions. Answers and explanations stay hidden until you submit; MCQs are auto-graded
    and the score counts only auto-graded questions. Open-ended answers show a model answer
    for self-review. Everything is labelled as practice material, not real exam questions.
  - **Content Preview** — the extracted text chunks with page/slide and section metadata.
- **Long documents**: summaries use map-reduce (and hierarchical condensing for very long
  documents). If a document cannot be processed within configured limits, generation fails
  with a clear error instead of silently truncating content.

Backend endpoints (all require `Authorization: Bearer <supabase access token>` and are
owner-scoped; another student's document id returns `404`):

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/documents` | Upload a PDF/PPTX (multipart field `file`) → 201 `DocumentOut` |
| `GET` | `/api/v1/documents` | List your documents (`limit`, `offset`, optional `status`) |
| `GET` | `/api/v1/documents/{id}` | Document metadata |
| `GET` | `/api/v1/documents/{id}/status` | Processing status (for polling) |
| `GET` | `/api/v1/documents/{id}/content` | Paginated extracted chunks with source metadata |
| `POST` | `/api/v1/documents/{id}/retry` | Retry processing of a failed document → 202 |
| `DELETE` | `/api/v1/documents/{id}` | Delete document, stored file and generated material → 204 |
| `POST` | `/api/v1/documents/qa` | One-off grounded Q&A over one or more owned ready documents |
| `POST`/`GET` | `/api/v1/documents/{id}/summaries` | Generate/get saved summaries (`short`, `detailed`, `section`, `key_points`, `definitions`, `revision_notes`) |
| `POST` | `/api/v1/documents/{id}/summaries/{summary_id}/regenerate` | Regenerate a saved summary |
| `DELETE` | `/api/v1/documents/{id}/summaries/{summary_id}` | Delete a saved summary → 204 |
| `POST`/`GET` | `/api/v1/documents/{id}/flashcards` | Generate/list grounded flashcards |
| `GET`/`DELETE` | `/api/v1/documents/{id}/flashcards/{flashcard_id}` | Get/delete one flashcard |
| `POST`/`GET` | `/api/v1/documents/{id}/practice-questions` | Generate/list practice questions (answers hidden in list) |
| `POST` | `/api/v1/documents/{id}/practice-questions/submit` | Submit answers → auto-graded results + explanations |
| `GET` | `/api/v1/documents/{id}/practice-questions/{question_id}` | Get one question |

Assistant messages accept an optional `document_ids` array (omitted keeps the
conversation's current selection, `[]` clears it). Summaries, flashcards and practice
generation are cached/saved per document and student, and AI-backed endpoints are rate
limited per student.

> **Verification note:** live Gemini calls (assistant, structured study material,
> grounded Q&A, assessments and grading) and live YouTube/Open Library calls were
> exercised with local backend credentials using a temporary in-memory database.
> Live Supabase Storage calls and pgvector SQL on a real PostgreSQL/Supabase database
> have **not** yet been executed; PostgreSQL DDL was validated offline. Backend tests
> still use fake AI/embedding/storage providers and SQLite, which does not validate
> pgvector or RLS behaviour.

### 3. Books and videos — discovery, workspace and personalization (Phases 3.1–3.3)

Phase 3 adds the authenticated backend for book discovery, educational video discovery,
saved resources, interaction history and transparent recommendations (3.1), the
`/books`, `/videos`, `/saved` and `/history` frontend workspace (3.2), and activity-aware
recommendation ranking and explanations using real saved/viewed/searched signals (3.3).

#### Provider setup and quotas

- **Google Books** (primary book provider): works without a key at Google's lower
  unauthenticated quota. To use your own project quota, enable *Google Books API* in Google
  Cloud Console, create an API key and set `GOOGLE_BOOKS_API_KEY` in `backend/.env`.
  Book endpoints work without this key.
- **Open Library** (alternative/fallback book provider): no key or setup required. Pass
  `provider=open_library` to book search/detail (and `book_provider=open_library` to
  recommendations). If a Google Books request fails, BrainBridge retries/falls back to
  Open Library and returns explicit `fallback_from` / `fallback_reason` metadata plus
  Open Library attribution in the API and UI; if the fallback is empty or also fails, the
  original Google Books error propagates honestly.
- **Provider resilience**: successful provider JSON is cached briefly (5-minute TTL,
  bounded 256-entry cache), transient GET failures are retried a bounded number of times
  with exponential backoff, and quota/rate-limit responses start a per-provider/credential
  cooldown instead of being hammered. Quota responses are never retried; errors are never
  cached or replaced with fabricated data.
- **YouTube Data API v3**: enable *YouTube Data API v3* in Google Cloud Console, create an
  API key and set `YOUTUBE_API_KEY` in `backend/.env`. Only the official API is used (no
  scraping). Without the key, video endpoints and `all`/`videos` recommendations return
  `503 youtube_not_configured`; book discovery and book-only recommendations keep working.
- Optional timeout: `RESOURCE_HTTP_TIMEOUT_SECONDS` (default 15, range 2–60). Run
  `alembic upgrade head` (reaches `0004_resources`) and apply
  `backend/supabase/migrations/0004_resources_rls.sql` in Supabase.
- Keys are read only by the backend. **Never** put `GOOGLE_BOOKS_API_KEY` or
  `YOUTUBE_API_KEY` in `frontend/.env`, any `VITE_` variable, logs or responses. Provider
  errors never include API keys or raw upstream payloads.

Provider quotas are controlled by the providers and shown in their consoles; BrainBridge
does not fake results when they are exhausted:

| Provider | Setup / quota notes | BrainBridge mapping |
|---|---|---|
| Google Books | Unauthenticated requests use a lower shared quota; setting `GOOGLE_BOOKS_API_KEY` uses your project's quota | rejected key → `503 resource_provider_authentication_failed`; quota/429 → `429 resource_provider_rate_limited` |
| Open Library | No key; be considerate with request volume | 5xx/network → `502 resource_provider_unavailable`; timeout → `504 resource_provider_timeout` |
| YouTube Data API v3 | Google Cloud default quota is 10,000 units/day per project (check your console). `search.list` costs 100 units and `videos.list` (duration enrichment) costs 1 unit, so each video search is roughly 101 units. A recommendations call for videos/all performs up to three searches (one per first three profile interests). | quota/429 → `429 resource_provider_rate_limited`; invalid key → `503 resource_provider_authentication_failed` |

#### Endpoints

All endpoints require `Authorization: Bearer <supabase access token>` and are scoped to the
current student's profile. They are documented under `/api/v1/resources/...` (the existing
app also mounts the v1 router unprefixed, so `/resources/...` resolves identically).
Missing or foreign saved items/history are never disclosed.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/resources/books/search` | `q` (required), `provider=google_books\|open_library` (default `google_books`), `limit` 1–40, `offset` → `{query, provider, provider_name, attribution, items, total, limit, offset, next_offset}` |
| `GET` | `/api/v1/resources/books/{provider}/{book_id}` | Provider details; Open Library keys containing `/` (e.g. `works/OL...W`) are supported. Records a viewed history entry |
| `POST` | `/api/v1/resources/books/saved` | Body `{provider?, provider_id}` (provider defaults to `google_books`). Fetches authoritative provider metadata and saves the returned snapshot → 201 `SavedBookOut`; duplicate per student → `409 resource_already_saved` |
| `DELETE` | `/api/v1/resources/books/saved/{saved_id}` | Remove a saved book and record `unsaved` → 204; missing/foreign → `404 saved_resource_not_found` |
| `GET` | `/api/v1/resources/videos/search` | `q` (required), `limit` 1–50, `page_token` → `{query, provider, attribution, items, total, limit, page_token, next_page_token}` from the official YouTube Data API |
| `GET` | `/api/v1/resources/videos/{video_id}` | YouTube video details, including duration when reported; records a viewed history entry |
| `POST` | `/api/v1/resources/videos/saved` | Body `{video_id}`. Fetches authoritative YouTube metadata and saves the snapshot → 201 `SavedVideoOut`; duplicate → `409 resource_already_saved` |
| `DELETE` | `/api/v1/resources/videos/saved/{saved_id}` | Remove a saved video and record `unsaved` → 204; missing/foreign → `404 saved_resource_not_found` |
| `GET` | `/api/v1/resources/saved` | Paginated (`limit` 1–50, `offset`), newest-first list of the student's saved books and videos; optional `resource_type=book\|video`; items are discriminated by `resource_type` |
| `GET` | `/api/v1/resources/recommendations` | `media_type=all\|books\|videos` (default `all`), `book_provider=google_books\|open_library`, `limit` 1–25; returns `interests`, `basis`, `activity`, `books`, `videos`, optional `message`; items add `matched_activity`, `score_breakdown`, `previously_viewed` |
| `GET` | `/api/v1/resources/history` | Paginated list of the student's `searched`/`viewed`/`saved`/`unsaved` history; optional `resource_type`, `action` |
| `POST` | `/api/v1/resources/history` | Record an explicit `searched` (requires `query`) or `viewed` (requires `provider_id`) event → 201 |

#### Behaviour guarantees

- **Real metadata only**: book fields the provider does not report stay `null` or `[]`
  (authors, description, publisher, published date, ISBN-10/13, language, subjects, cover
  URL); video fields the API does not report stay `null` (channel, description, thumbnail,
  published date, duration). Malformed items are skipped; untitled items are never
  invented. Each result carries provider attribution (`Google Books API`, `Open Library
  API`, or `YouTube Data API v3`).
- **Saved snapshots**: saving always re-fetches the authoritative record from the provider
  and stores it for the student; client-supplied metadata is never trusted. A failed
  provider lookup stores nothing and writes no history.
- **History**: successful searches, detail views, saves and unsaves are recorded
  automatically; failed provider calls record nothing. `POST /history` only accepts
  `searched` and `viewed`. All reads are owner-scoped. The frontend records views by
  opening real detail dialogs (the detail GET writes the `viewed` entry server-side) and
  never mirrors history in `localStorage`.
- **Transparent recommendations**: computed only from real profile data, provider metadata
  and the student's recorded activity — never from invented history or preferences. Up to
  the first three `student_interests` categories (sorted) are searched; if there are no
  interests, the student's `programme` is used; if neither exists and no activity exists,
  no provider call is made and an empty result with an explanatory `message` is returned.
  The original Phase 3.1 interest/programme keyword rules are preserved (interest phrase
  in title/subjects/description `+1.0`; interest tokens `+1.5` in title/subjects, `+0.5`
  in description, `+0.25` in author/publisher/channel metadata; programme tokens `+0.5`
  in title/subjects or `+0.25` in description). Phase 3.3 adds bounded activity signals
  from real saved resources (up to 3 per type), explicit `searched` history (up to 3
  distinct queries) and `viewed` history fetched from the provider (up to 2 per type;
  saved items are not double-counted; a failed provider lookup simply drops that signal):
  phrase matches `+0.5`, title/subjects tokens `+0.75`, description `+0.25`, metadata
  `+0.1`, each source weighted saved `0.8` / searched `0.6` / viewed `0.5`, capped at
  `1.5` per source and `4.0` in total. Tokens found in at least two distinct activity
  sources add a bounded recurring-topic bonus (`+0.3` each, max `0.6`). Saved candidates
  are excluded; previously viewed candidates take a small penalty (up to `1.0`); and
  top-N selection applies a topic-diversity penalty (`0.35` per overlapping selected
  title, max `0.7`). Results with score ≤ 0 are filtered out; remaining items are ranked
  and returned with `score`, `matched_interests`, `matched_terms`, the additive fields
  `matched_activity`, `score_breakdown` and `previously_viewed`, plus an honest `reason`
  and top-level `basis`/`activity` labels (`interest:`, `programme:`, `saved:`,
  `searched:`, `viewed:`). With no profile interests/programme and no activity the
  response falls back to the explanatory empty state. Signals are literal metadata/query
  matches only: the engine never infers mastery, sensitive traits or unrecorded activity.
  The recommendation call itself does not write history rows.
- **Errors**: `503 youtube_not_configured`; `404 resource_not_found` (unknown provider
  detail); `409 resource_already_saved`; `404 saved_resource_not_found`; `422
  invalid_resource_query` / `invalid_resource_provider` / `validation_error`; `503
  resource_provider_authentication_failed`; `429 resource_provider_rate_limited`; `502
  resource_provider_unavailable` or `resource_provider_invalid_response`; `504
  resource_provider_timeout`.
- **Rate limits** (per student, in-process sliding window): book/video search 60/min,
  detail 60/min, save and unsave 30/min each, recommendations 20/min, explicit history
  recording 60/min. Saved/history list endpoints remain authenticated and owner-scoped.

#### Frontend workspace (Phase 3.2)

Routes are inside the authenticated app shell (sidebar/topbar/mobile navigation preserved):

- `/books` — **Discover Books**: provider filter (Google Books / Open Library), explicit
  search and guarded debounced auto-search (≥2 characters, 450 ms), incremental offset
  pagination with duplicate de-duplication, book cards with real cover or an honest cover
  fallback, authors, publisher/date, subjects, description, provider attribution and only
  safe supplied provider links; save/unsave; recommendation panel with basis/activity
  signals and reasons; full details dialog (all metadata incl. ISBN/language/subjects,
  focus trap, Escape close, focus restore, retryable error without losing known metadata).
- `/videos` — **Learn Through Videos**: YouTube search via the backend only, token
  pagination with a repeated-token guard, video cards (thumbnail/fallback, title, channel,
  publication date, duration, description, attribution) and "Open on YouTube" only for a
  real `youtube` id plus a safe `video_url`; save/unsave, recommendations and details
  dialog.
- `/saved` — **Saved Library**: backend-persisted saved books and videos with All/Books/
  Videos tabs, offset pagination ("Showing X of Y"), unsave removal that refreshes cards,
  and details dialogs. `localStorage` is never the source of truth.
- `/history` — **Resource History**: owner-scoped `searched`/`viewed`/`saved`/`unsaved`
  entries with resource-type tabs and action filter, cleared-filter empty state, offset
  pagination and details dialogs for entries with valid provider ids.
- **States and accessibility**: loading skeletons/spinners with honest labels, empty and
  filtered-empty states, provider-unavailable/auth-expired/rate-limit error titles with
  retry, end-of-results messages, no endless pagination; responsive card grids, labels,
  dialog semantics, keyboard tabs and theme tokens. No i18n framework exists in the
  project, so the workspace is English-only. React Query keys are scoped by `userId`,
  saves/unsaves invalidate saved/recommendation/history caches, and opening details
  invalidates history/recommendations because the server records a real `viewed` entry.
  The Dashboard "Recommended resources" card links to these pages instead of claiming
  recommendations depend on assessments.

> **Verification note (Phases 3.1–3.3; updated 2026-12-22):** live YouTube Data API v3,
> Open Library and Google Books → Open Library fallback calls were verified with real
> backend credentials using a disposable in-memory SQLite database and real providers
> (search, detail, save, saved list, history and recommendations, including
> `fallback_from=google_books` / `fallback_reason=authentication_failed`). Direct Google
> Books remains upstream-blocked: the configured key returns 403 permission denied and
> unauthenticated requests return 429 daily quota exhausted. Backend provider tests also
> inject mocked HTTP transports (`httpx.MockTransport`); PostgreSQL execution of
> `0004_resources` / `0004_resources_rls.sql`, live Supabase Storage/RLS and real-browser
> authenticated E2E remain unverified pending `DATABASE_URL` and deployment. The SQLite
> migration chain was validated offline for PostgreSQL DDL.

### 4. Assessments, gamification and personalized learning (Phases 4–5)

Migration `0005_assessments_gamification` adds `assessments`, `assessment_questions`,
`assessment_attempts`, `attempt_answers`, `achievement_definitions`,
`student_achievements`, `xp_transactions`, `learning_activities`, `study_plans` and
`study_plan_items`, and `backend/supabase/migrations/0005_assessments_gamification_rls.sql`
applies owner-scoped RLS. No new environment variables are required: assessments reuse the
existing `GEMINI_API_KEY` / `GEMINI_MODEL` / `AI_TIMEOUT_SECONDS` provider configuration.
Gemini is required only for generation, semantic short-answer grading fallback and
mistake explanations; gamification, insights, recommendations and study plans are
deterministic backend logic and work without AI.

#### Workflows

- **`/assessments` (Weekly Assessments)** — real dashboard stats, recommended topics,
  ready study documents, in-progress attempts to resume, generated assessments, topic
  performance bars only when a topic has ≥3 graded answers, and paginated attempt history
  with status filters. The creation form accepts 1–6 topics, an optional title/programme,
  difficulty (`easy` / `medium` / `hard`), question count (1–15), optional question-type
  subset, response language (`en` / `ta`), an optional ready document to ground the
  assessment in, and optional pasted study material (≤6,000 characters). At least one
  topic or a ready document is required.
- **`/assessments/:assessmentId`** — overview and Start/Resume; with `?attempt=<id>` it
  loads the owned attempt into the taking flow. Draft answers are kept in browser
  `localStorage` per attempt (non-authoritative convenience draft only), cleared after a
  successful submit, and guarded with a before-unload prompt. Question navigation,
  progress, answered/unanswered indicators, previous/next, and a submit confirmation
  dialog prevent accidental answer loss. Already-submitted attempts redirect to results.
- **`/assessments/:assessmentId/results/:attemptId`** — total score/percentage,
  correct/incorrect/unanswered/needs-review counts, completion time, rewards (XP, level
  change, new achievements), topic-wise performance, full per-question review (your
  answer, correct answer, explanation, source reference/excerpts, grading method), and an
  optional **Explain my mistake** action for incorrect answers only.
- **`/gamification` (Gamified Learning)** — XP, level and progress to the next level,
  current/best streak and active-today flag, earned vs locked badges with real progress,
  XP rules, paginated XP ledger, paginated verified learning activity history, and honest
  empty states for new learners.
- **`/study-plan`** — this week's lightweight plan (generated on request or loaded if it
  already exists), tasks with topic/type/priority/reason/target and real completion
  status, plus learning insights (overall performance, trend, strongest topics, topics to
  revisit, repeated mistakes, weak question types, insufficient-data notes) and
  evidence-based recommendation cards. The Dashboard and Progress pages consume the same
  real data.

#### Question types and grading

| Type | Deterministic grading | Notes |
|---|---|---|
| `mcq` (single-select) | Yes, exact option match | Options validated for count/uniqueness |
| `multiple_select` | Yes, set equality with the answer key | Partial selections are incorrect |
| `true_false` | Yes, exact match on `True` / `False` | |
| `short_answer` | Exact normalized match first (case/whitespace), otherwise structured AI evaluation | AI returns schema-validated correctness, points, feedback and confidence; low confidence, uncertain, malformed or unavailable AI marks the answer `needs_review` — no score is invented |

Unanswered questions count as unanswered (0 points, not incorrect). Each question has a
real points value; `score_points / max_points` is the stored score. While any answer is
`needs_review`, `percentage` is `null` (shown as a **provisional score**) and the UI
explains why; needs-review answers also earn no correct-answer XP. AI prompts contain only
the question, options, student answer, answer key and bounded source excerpt; keys, raw
prompts and unnecessary personal data are never logged.

#### Submission and integrity guarantees

- Generation output is validated by strict Pydantic schemas (`extra="forbid"`, bounded
  counts/lengths) against the request and the supplied document excerpts; invented
  document pages/slides are rejected. AI failures return the existing safe `ai_*` errors
  and store nothing.
- Public assessment/take payloads never include answers, explanations or grading data.
- Submitting requires ownership and an `in_progress` attempt. The server validates every
  answer against the assessment's questions, grades on the server, and writes answers,
  attempt totals, XP ledger rows, learning activity, achievements and level-up evidence
  inside a single transaction. A conditional `in_progress → submitted` claim plus unique
  idempotency keys make retries/resubmissions return the stored result without regrading
  or double-awarding XP, badges or activity.
- Missing and foreign assessment/attempt/question ids are indistinguishable (`404`).
- Rate limits (per student, in-process sliding window): generate 10/min, submit 30/min,
  mistake explanation 15/min, assessment/gamification/insight reads 120/min, study-plan
  generate 20/min, complete 60/min.

#### Gamification rules (single source: `backend/app/services/gamification/rules.py`)

- **XP**: `+20` for completing/submitting an assessment, `+5` per correctly answered
  question, `+20` bonus for a perfect score (100% with no answers needing review). Each
  event is an append-only `xp_transactions` row with a unique idempotency key
  (`assessment_attempt:{id}:completion`, `:correct_answers`, `:perfect`).
- **Levels**: thresholds `0, 100, 250, 450, 700, 1000, 1400, 1900, 2500, 3200, 4000, 5000`
  with titles `Curious Starter`, `Focused Learner`, `Consistent Explorer`,
  `Skilled Thinker`, `Confident Achiever`, `Knowledge Builder`, `Strategic Learner`,
  `Topic Explorer`, `Mastery Seeker`, `Learning Champion`, `Advanced Scholar`,
  `BrainBridge Master`. Level-ups are reported from stored before/after totals.
- **Streaks**: derived from distinct `learning_activities.activity_date` values (UTC
  calendar days). Multiple verified activities on the same day count once. The current
  streak stays alive only when the latest activity day is today or yesterday; best streak
  is the longest consecutive run of recorded days. Page visits and idle sessions are
  never recorded as activity.
- **Achievements**: `first_assessment` (1 submitted assessment), `first_perfect_score`
  (1 perfect score with no needs-review answers), `five_assessments` (5),
  `ten_assessments` (10), `three_day_streak` (best streak ≥3), `seven_day_streak` (best
  streak ≥7), `consistent_learner` (≥10 distinct verified activity days), `topic_mastery`
  (≥3 graded answers in one topic with ≥80% accuracy). Conditions are evaluated
  server-side on real stored evidence; awards are unique per student and achievement, and
  achievements cannot be granted directly by clients.

#### Personalized insights, recommendations and study plan

All personalization is computed from the authenticated student's persisted profile
(programme, interests), attempts, per-question answers, graded topic performance,
repeated mistakes from real answers, uploaded documents and their practice results,
verified learning activity, and genuine saved/viewed resource history. Nothing is
fabricated or inferred about sensitive traits, and opening a resource is never treated as
mastery.

- **Topic classification** happens only with ≥3 graded answers on the topic: `strength`
  at ≥75% accuracy; `needs_improvement` below 60% with ≥2 incorrect answers across ≥2
  assessments; otherwise `developing` with an evidence note. A single low score is never
  labelled a permanent weakness.
- **Weak question types** require ≥3 graded answers of that type; below 75% accuracy they
  are flagged as `developing` or `needs_improvement` (<60%).
- **Repeated mistakes** are topics with ≥2 incorrect answers across ≥2 assessments and
  <60% accuracy, including the question types and last missed time.
- **Trend** uses up to the last 5 scored attempts with a ±5-point threshold
  (`improving` / `declining` / `stable`, otherwise `not_enough_data`).
- **Recommendations** are deterministic, explainable cards with `what`, `why`, evidence
  signals, priority and a real action route: take a first assessment, resume an in-progress
  attempt, revisit repeated mistakes (`/assessments?topic=...` prefills the creation form),
  practise lower recent performance, review relevant uploaded material (`/materials`),
  explore a book/video for an interest (`/books` / `/videos`), or continue a routine.
- **Weekly study plan** is deterministic and generated for the current UTC week
  (Monday–Sunday); requesting generation again in the same week returns the existing
  plan. It contains a light, realistic set of revision/assessment tasks, uploaded-material
  review suggestions and interest-based resource suggestions, each with a short reason, and
  it never guarantees score improvement. Assessment tasks auto-complete only when a
  post-plan submitted attempt provides matching real answered/graded evidence (manual
  "mark complete" verifies that evidence or returns `409 verified_activity_required`).
  Informational review/resource suggestions have `completion_rule: "none"`,
  `can_mark_complete: false`, and cannot be marked complete (`409
  plan_completion_not_supported`). Attempts from before the plan do not verify tasks.

#### API endpoints (all require a Supabase Bearer token; `/api/v1` prefix)

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/assessments/dashboard` | Real stats, recommended topics, ready documents, in-progress/recent attempts |
| `GET` | `/assessments/history` | Owned attempt history (`status`, `assessment_id`, `limit` 1–50, `offset`) |
| `POST` | `/assessments/generate` | AI-generate a topic/document-grounded assessment → 201 `AssessmentDetailOut` |
| `GET` | `/assessments` | List owned assessments (`limit` 1–50, `offset`) |
| `GET` | `/assessments/{assessment_id}` | Assessment metadata and questions without answers |
| `POST` | `/assessments/{assessment_id}/attempts` | Start or resume an in-progress attempt → 201 `AttemptTakeOut` |
| `GET` | `/assessments/{assessment_id}/attempts/{attempt_id}` | Owned attempt with questions (no answers) |
| `POST` | `/assessments/{assessment_id}/attempts/{attempt_id}/submit` | Validate, grade, persist and reward atomically; idempotent |
| `GET` | `/assessments/{assessment_id}/attempts/{attempt_id}/results` | Graded result, topic performance, answer review and rewards |
| `POST` | `/assessments/{assessment_id}/attempts/{attempt_id}/questions/{question_id}/explain` | Grounded AI explanation for an incorrect answer |
| `GET` | `/gamification/dashboard` | Summary, achievements (earned/locked), XP rules, recent ledger/activity, stats |
| `GET` | `/gamification/summary` | Compact XP/level/streak/badge summary |
| `GET` | `/gamification/xp` | Paginated append-only XP ledger (`limit` 1–100, `offset`) |
| `GET` | `/gamification/activity` | Paginated verified learning activity (`limit` 1–100, `offset`) |
| `GET` | `/learning/insights` | Overall performance, topic analysis, weaknesses, repeated mistakes, trend, recommendations |
| `GET` | `/study-plan` | Current UTC week's plan (or `null`) with `can_generate` and an explanatory note |
| `POST` | `/study-plan/generate` | Create or return this week's plan → `StudyPlanOut` |
| `POST` | `/study-plan/items/{item_id}/complete` | Verify real activity and mark a supported task complete |

`GET /api/v1/dashboard` now also returns `gamification` and `insights` alongside the
existing `profile` and `metrics`; both can be `null` for a learner with no records yet.
Domain errors include `404 assessment_not_found` / `attempt_not_found` /
`study_plan_item_not_found`, `409 assessment_already_submitted` /
`assessment_not_submitted` / `verified_activity_required` /
`plan_completion_not_supported`, and `422 invalid_assessment_answer` /
`invalid_assessment_request`.

#### Frontend

- Routes `/assessments`, `/assessments/:assessmentId`,
  `/assessments/:assessmentId/results/:attemptId`, `/gamification` and `/study-plan` are
  wired inside the protected `AppLayout`; navigation entries and Dashboard quick access
  use the shared config. All UI copy is English because the project has no frontend i18n
  framework; `en`/`ta` only selects the language of AI-generated assessment content.
- Pages use the existing BrainBridge light/dark design tokens, responsive grids,
  keyboard-operable controls and dialogs, reduced-motion support, labelled progress bars,
  honest loading/error/empty states and retry buttons. TanStack Query keys are scoped by
  user id, and successful submissions/generation/plan changes invalidate the related
  assessment, gamification, insights, study-plan and dashboard caches.
- The frontend never computes XP, levels, streaks, grades, percentages or achievements
  itself; it renders server-returned values and hides accuracy visualisations when the
  graded evidence is insufficient.

> **Verification note (Phases 4–5; updated 2026-12-22):** live Gemini
> (`gemini-3.5-flash-lite` + `gemini-embedding-001`) was exercised with local backend
> credentials using a disposable in-memory SQLite database: assistant, structured
> outputs, grounded document Q&A with citations, summaries, flashcards, practice
> generation/submission, assessment generation/start/submission (auto + AI grading) and
> mistake explanations. Backend tests inject mocked AI providers and cover generation
> validation, grading, idempotent submission, rewards, streaks/timezones, achievements,
> insights, study plans, ownership and rollback (full backend suite: **672 passed**).
> Frontend tests mock the typed API client and cover all pages, interactions, errors and
> routes (**151 tests / 21 files**). PostgreSQL execution of migration `0005` and RLS SQL,
> a human-reviewed grading-quality sample and real-browser accessibility remain open in
> `docs/PRODUCTION_READINESS.md`.

---

## Phase 6 — Integration, security and deployment readiness

Phase 6 reviewed the Phase 1–5 product end to end without rebuilding features. Summary
and honest boundaries:

- **Backend/API integration**: route inventory (~105 OpenAPI paths), auth/profile,
  assistant, documents/RAG, resources, assessments, gamification, personalization and
  frontend typed API client were cross-checked; error envelopes and user scoping align.
- **Security hardening added**:
  - JWT `iss` is verified when `SUPABASE_JWT_ISSUER` is set or derived from
    `SUPABASE_URL` (`/auth/v1`), alongside signature, expiry and audience checks.
  - CORS disables browser credentials (`allow_credentials=False`; Bearer auth only).
  - Absolute request-body size cap (including chunked bodies) returns safe `413`.
  - Production disables `/docs` and `/openapi.json` unless `PUBLIC_API_DOCS=true`.
  - In-process rate-limiter buckets are pruned so memory stays bounded.
  - Document processing re-verifies that a stored object path belongs to the document
    owner and id before download, rejecting tampered paths.
  - RLS SQL `0001`–`0005` makes all Phase 1–5 tables read-only for authenticated client
    keys (backend-only writes), preserving private owner-folder Storage reads.
- **Performance**: protected routes are lazy-loaded with `React.lazy`/`Suspense` and
  Vite vendor chunking splits React, Supabase, React Query, router, icons and Framer
  Motion. The main JS chunk dropped from ~983 kB to ~144 kB (largest vendor chunk
  ~233 kB) and the >500 kB build warning is gone.
- **Accessibility**: added a shared focus-trap hook for mobile navigation, the assistant
  conversation drawer, assessment submit confirmation and document delete confirmation;
  Framer Motion respects `useReducedMotion`.
- **Localization**: the UI remains **English-only**; `en`/`ta` selects AI-generated
  content language only. A post-release i18n approach is documented in
  `docs/PRODUCTION_READINESS.md`.
- **Verification boundaries**: local backend tests (**672 passed**), `pip check`, offline
  PostgreSQL Alembic DDL generation, SQLite Alembic `upgrade`/`check`/`downgrade`,
  frontend typecheck, Vitest (**151 passed / 21 files**) and production build pass. Live
  Gemini (`gemini-3.5-flash-lite`), YouTube Data API v3, Open Library and Open Library
  fallback were verified with real credentials; direct Google Books remains blocked
  upstream (403 permission failure with the configured key and 429 quota exhaustion
  without it). Supabase auth configuration/JWKS reachability was verified, but PostgreSQL
  migration execution, two-user RLS/Storage checks, real-browser authenticated E2E and
  hosting deployment remain open in `docs/PRODUCTION_READINESS.md`.

Release status: **Production configuration prepared — deployment, Supabase
PostgreSQL/RLS/Storage and browser E2E pending**. See
[`docs/PHASE6_RELEASE_SUMMARY.md`](docs/PHASE6_RELEASE_SUMMARY.md),
[`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) and
[`docs/PRODUCTION_READINESS.md`](docs/PRODUCTION_READINESS.md).

---

## Local development

### Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env      # then fill in real values
alembic upgrade head             # creates all tables, then run the SQL from step 8
uvicorn app.main:app --reload --port 8000
```

- API root: <http://localhost:8000>
- Health check: <http://localhost:8000/health>
- OpenAPI docs: <http://localhost:8000/docs> (available in development; disabled by
  default when `ENVIRONMENT=production` unless `PUBLIC_API_DOCS=true`)

If `DATABASE_URL` is not set the backend falls back to a local SQLite file
(`backend/brainbridge_dev.db`) so you can run and test the API before Supabase exists. This
fallback is for local development only; it has no RLS.

### Frontend

```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

The app is served at <http://localhost:5173> and proxies nothing — it calls the backend
directly at `VITE_API_BASE_URL`.

## Verification commands

```powershell
# Backend
cd backend
.\.venv\Scripts\python.exe -m pip install -r requirements.txt   # after dependency changes
.\.venv\Scripts\python.exe -m pytest -v

# Frontend
cd frontend
npm run typecheck
npm test
npm run build
```

## Environment variables

See `backend/.env.example` and `frontend/.env.example`. Both contain placeholders only. Real
`.env` files are git-ignored.

**Never** put `GEMINI_API_KEY`, `GOOGLE_BOOKS_API_KEY`, `YOUTUBE_API_KEY`, the Supabase JWT
secret, or the Supabase service-role key in the frontend. Only the Supabase URL and anon
key are public by design.

## Documentation

- [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md) — phased delivery plan
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — system design, auth flow, data model
- [`docs/BUILD_STATUS.md`](docs/BUILD_STATUS.md) — current state, commands run, known gaps
- [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) — Vercel/Netlify frontend, Render/Railway-style
  backend, Supabase setup and rollback
- [`docs/PRODUCTION_READINESS.md`](docs/PRODUCTION_READINESS.md) — checklist, localization
  scope/plan and external verification commands
- [`docs/PHASE6_RELEASE_SUMMARY.md`](docs/PHASE6_RELEASE_SUMMARY.md) — Phase 6 changes,
  verification and release recommendation
- `render.yaml`, `frontend/vercel.json`, `frontend/netlify.toml` — preview deployment
  configs (no deployment performed)

## 🚀 Live Demo

**BrainBridge is deployed and accessible online!**

🌐 **Live Application:** [https://brain-bridge-5417.vercel.app/](https://brain-bridge-5417.vercel.app/)

Open the link above to access BrainBridge, register or log in, and explore the application.
