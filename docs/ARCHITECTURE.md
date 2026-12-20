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
│  └── Storage (private document buckets — Phase 2)             │
└───────────────────────────────────────────────────────────────┘
```

External AI and content providers are called **only** from the backend:

```
FastAPI service layer ──▶ AIProvider (app/services/ai)
                          └── GeminiProvider ──▶ Google Gemini API via google-genai (Phase 2.1+)
                      ──▶ Google Books / Open Library (Phase 3)
                      ──▶ YouTube Data API v3 (Phase 3)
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
   Signature, expiry, and `aud` (`authenticated`) are all checked.
4. `get_current_user` turns verified claims into an `AuthenticatedUser(id, email, role)`.
5. `get_current_profile` loads the student's `profiles` row, provisioning it on first
   authenticated request (`ON CONFLICT DO NOTHING` semantics). This makes the system work
   with or without the Supabase `handle_new_user` trigger.
6. **Every** query for student-owned data filters on `profiles.user_id == user.id`. There is no
   endpoint that accepts a user id from the client.

Defence in depth: the Supabase SQL migrations also enable RLS on `profiles`,
`student_interests`, `conversations`, and `messages` so that even a leaked anon key cannot
read another student's rows. The backend connects with a database role that bypasses RLS
by design; application-level scoping is therefore mandatory and is covered by tests.

For assistant resources the service resolves the conversation by `(conversation_id,
profile_id)` in one query. A missing conversation and another student's conversation both
return `404 conversation_not_found`, so the API never reveals whether a foreign id exists.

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
    core/
      config.py             pydantic-settings, cached
      security.py           JWT verification
      errors.py             AppError hierarchy + handlers (incl. ConflictError 409)
      logging.py            request-id logging
      rate_limit.py         in-process sliding window limiter
    models/                 SQLAlchemy 2.0 declarative models (profile, assistant)
    schemas/                Pydantic request/response models (ai.py, assistant.py)
    services/               business logic (profile, dashboard, assistant_service,
                            assistant_prompt)
    services/ai/            AIProvider interface, GeminiProvider, provider factory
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

## Frontend structure

```
frontend/src/
  components/common/        Button, Card, Input, Select, EmptyState, ErrorState, Toast…
  components/layout/        Sidebar, Topbar, MobileNav
  components/dashboard/     dashboard-specific composition
  components/assistant/     ConversationSidebar, MessageBubble, TypingIndicator
  pages/                    one file per route (AssistantPage = live chat workspace)
  layouts/                  AppLayout (shell), AuthLayout (centred card)
  context/                  AuthContext, ThemeContext, ToastContext
  hooks/                    useProfile, useDashboard, useAssistant
  services/                 supabase client, typed API client
  routes/                   ProtectedRoute, AppRoutes
  types/                    shared API types
  utils/                    validation schemas, formatting
  styles/                   Tailwind entry, CSS design tokens
```

State ownership:
- **Server state** → TanStack Query (profile, dashboard, AI status, conversations,
  conversation detail).
- **Auth session** → `AuthContext` (single Supabase subscription).
- **Theme** → `ThemeContext` + `localStorage`, `class` on `<html>`.
- **Form state** → React Hook Form + Zod.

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
only access rows whose conversation belongs to their own `profiles.user_id = auth.uid()`.

Later phases add `documents`, `document_chunks`, `summaries`, `saved_books`, `saved_videos`,
`video_history`, `assessments`, `questions`, `student_answers`, `assessment_results`,
`topic_performance`, `learning_activities`, `daily_streaks`, `xp_transactions`,
`achievements`, `student_achievements` — each with its own migration.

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

Phase 1 implements this for Supabase auth and the database connection.

## Known limitations (Phase 1 + 2.1 + 2.2)

- The rate limiter is per-process and in-memory; production needs Redis or an edge limiter.
- The SQLite fallback used for local development and tests has no RLS and does not enforce
  foreign keys by default (the assistant service therefore deletes child messages
  explicitly).
- Dashboard metrics are limited to values that can be honestly derived from the profile
  rows (profile completeness, membership age, interest count). No learning metrics are
  shown because no learning data exists yet.
- The AI provider layer was verified with injected fake SDK clients / fake providers in
  tests, not against a live Gemini key (no key is present in this workspace). Structured
  output validation is done in BrainBridge after generation; the SDK's own schema
  enforcement is a secondary guard.
- Assistant replies are non-streaming: the HTTP request completes only when the full reply
  is ready (bounded by `AI_TIMEOUT_SECONDS`, default 30 s). Replies use the model's general
  knowledge plus profile context — there is no document RAG yet. Conversation history sent
  to the provider is bounded to 20 messages / 24,000 characters; older messages remain
  stored and visible in the UI but are not re-sent.
