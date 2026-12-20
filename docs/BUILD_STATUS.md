# BrainBridge — Build Status

_Last updated: 2026-12-20_

## Completed phases

- **Phase 1 — Foundation (complete)**
- **Phase 2.1 — AI Provider Architecture with Google Gemini (complete)**
- **Phase 2.2 — AI Assistant and Conversation Persistence (complete)**

Every module not yet built renders an explicit "Planned for Phase N" page rather than
simulated content. Only `/assistant` is live; `/materials`, `/books`, `/videos`,
`/assessments`, and `/gamification` remain honest planned pages.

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
| `GEMINI_API_KEY` (+ optional `GEMINI_MODEL`, `AI_TIMEOUT_SECONDS`) | Google Gemini | Assistant replies and all later AI features |
| `YOUTUBE_API_KEY` | YouTube Data API v3 | Phase 3 videos |
| `GOOGLE_BOOKS_API_KEY` (optional) | Google Books | Phase 3 books |

`GEMINI_API_KEY` exists only in the backend environment. The frontend never receives it,
and neither `/health` nor `/api/v1/ai/status` exposes it.

To use the assistant against a real database, apply the new migration:
`alembic upgrade head` for `DATABASE_URL`, or run `0001_*.sql` then
`backend/supabase/migrations/0002_assistant_rls.sql` in the Supabase SQL editor.

## Next recommended step

**Phase 2.3 — Study document workspace**:
1. Private Supabase Storage bucket + `documents` table and RLS policies.
2. Upload endpoint with type/size validation, PyMuPDF / python-pptx text extraction, status
   tracking (`uploaded → processing → ready / failed`) with honest failure states.
3. Chunking + embeddings (pgvector) and retrieval, then RAG answers with page/slide
   citations in the existing assistant conversations.
4. Summaries, key concepts, definitions, formulas, flashcards, and practice questions.
