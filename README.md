# BrainBridge

**Your Personal AI Learning Companion** — *Learn Smarter. Understand Deeper.*

BrainBridge is a learning platform for engineering students. Students ask questions, study
their own PDF/PPT material, discover real books and educational videos, take weekly
assessments, and receive explainable recommendations based on their own recorded activity.

> **Status: Phase 1 (Foundation) complete; Phase 2 in progress.** Phases 2.1 (AI provider
> layer via Google Gemini through the official `google-genai` SDK) and 2.2 (AI Assistant
> with saved conversations and English/Tamil replies) are implemented and tested. The
> document workspace, summaries, and RAG follow in the next Phase 2 steps. See
> [`docs/BUILD_STATUS.md`](docs/BUILD_STATUS.md) for exactly what exists.
> Nothing in this repository presents fabricated student data, fabricated AI answers,
> or simulated API responses.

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

BrainBridge integrates with three external services. **All are required for the full
product**, and each has an honest "configuration required" state in the UI when missing.

| Service | Purpose | Required for |
|---|---|---|
| **Supabase** | PostgreSQL, Auth, private Storage | Sign-in, all persisted data |
| **Google Gemini** | AI assistant, summaries, assessments | Phase 2+ |
| **YouTube Data API v3** | Educational video library | Phase 3 |

Phase 1 runs with **Supabase only**. Without Supabase credentials the app starts and shows a
configuration screen instead of pretending to authenticate anyone. With Supabase
configured but no `GEMINI_API_KEY`, sign-in and all saved conversations still work; the
assistant explains that AI is not configured and disables sending instead of returning a
fake reply.

### 1. Supabase setup

1. Create a project at <https://supabase.com>.
2. Project Settings → API: copy the **Project URL** and the **anon public key** into
   `frontend/.env` (`VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`).
3. Project Settings → API: copy the **JWT secret** (legacy projects) or note the JWKS URL
   (new projects) into `backend/.env` as `SUPABASE_JWT_SECRET` or `SUPABASE_JWKS_URL`.
4. Project Settings → Database: copy the **connection string** into `backend/.env` as
   `DATABASE_URL` (use the `postgresql+psycopg://...` form, port 5432 or the pooler).
5. Create the tables: from `backend/`, with `DATABASE_URL` pointing at the project
   database, run `alembic upgrade head` (migrations `0001_initial` and `0002_assistant`
   create `profiles`, `student_interests`, `conversations`, and `messages` with their
   constraints and indexes).
6. In the Supabase SQL editor, run the files in `backend/supabase/migrations/` in order:
   - `0001_profiles_rls.sql` — RLS policies for `profiles` / `student_interests` and the
     trigger that provisions a profile for each new auth user;
   - `0002_assistant_rls.sql` — RLS policies for `conversations` / `messages` (defence in
     depth; the FastAPI app already scopes every query by the verified user id).
7. Authentication → Providers → Email: enable it. Authentication → URL Configuration: add
   `http://localhost:5173/reset-password` as a redirect URL.

### 2. Gemini setup (Phase 2 — AI provider layer and AI Assistant)

BrainBridge calls Gemini through the official
[`google-genai`](https://pypi.org/project/google-genai/) Python SDK, only from the
backend.

1. Create an API key at <https://aistudio.google.com/apikey>.
2. In `backend/.env` set:

   ```dotenv
   AI_PROVIDER=gemini
   GEMINI_API_KEY=<your-api-key>
   GEMINI_MODEL=gemini-2.5-flash
   AI_TIMEOUT_SECONDS=30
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
provider can be added later without touching feature code. Embeddings for RAG are not
implemented yet.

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

Assistant replies are general tutoring answers based on the model's knowledge and your
profile. They are **not** grounded in uploaded course documents yet (that is the next
Phase 2 step).

### 3. YouTube Data API (Phase 3)

Enable *YouTube Data API v3* in Google Cloud Console and set `YOUTUBE_API_KEY` in
`backend/.env`.

---

## Local development

### Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env      # then fill in real values
alembic upgrade head             # creates all tables, then run the SQL from step 6
uvicorn app.main:app --reload --port 8000
```

- API root: <http://localhost:8000>
- Health check: <http://localhost:8000/health>
- OpenAPI docs: <http://localhost:8000/docs>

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

**Never** put `GEMINI_API_KEY`, `YOUTUBE_API_KEY`, the Supabase JWT secret, or the Supabase
service-role key in the frontend. Only the Supabase URL and anon key are public by design.

## Documentation

- [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md) — phased delivery plan
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — system design, auth flow, data model
- [`docs/BUILD_STATUS.md`](docs/BUILD_STATUS.md) — current state, commands run, known gaps
