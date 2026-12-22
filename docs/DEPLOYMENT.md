# BrainBridge Deployment Guide

This guide prepares a production deployment. No deployment was performed while
writing these instructions, and hosting providers were not smoke-tested from this
workspace. The preview configs are intentionally minimal and use no paid resources.

## Topology

| Component | Suggested host | Notes |
|---|---|---|
| React SPA (`frontend/`) | Vercel or Netlify | Static build, SPA rewrite to `/index.html`, only public `VITE_*` variables |
| FastAPI API (`backend/`) | Render or Railway-style Python web service | Single instance to start; run database migrations before opening traffic |
| PostgreSQL + Auth + Storage | Supabase | PostgreSQL with `pgvector`, Auth email provider, private Storage bucket |
| AI + resources | Google Gemini, YouTube Data API v3, Google Books / Open Library | Keys stay on the backend only |

The backend is stateless for authentication, but document processing uses FastAPI
`BackgroundTasks` and rate limiting is in-process. A multi-instance deployment needs an
external worker/queue and Redis or an edge rate limiter before scaling horizontally.

## 1. Prepare Supabase

1. Create the project and enable the `vector` (pgvector) extension.
2. Create a **private** Storage bucket named `study-materials` (or change both
   `SUPABASE_STORAGE_BUCKET` and the bucket id literals in
   `backend/supabase/migrations/0003_documents_rls.sql`).
3. In **Authentication -> URL Configuration**, add the production frontend URLs, e.g.
   `https://app.example.com/reset-password` and `https://app.example.com`, plus local
   `http://localhost:5173/reset-password` if needed. Enable the Email provider.
4. Take a backup/snapshot before running schema changes.
5. From `backend/` with `DATABASE_URL` set, run `alembic upgrade head`. Verify with
   `alembic current` and `alembic check`.
6. Run the SQL files in `backend/supabase/migrations/` in order in the Supabase SQL
   editor: `0001_profiles_rls.sql`, `0002_assistant_rls.sql`,
   `0003_documents_rls.sql`, `0004_resources_rls.sql`,
   `0005_assessments_gamification_rls.sql`.
   - All Phase 1-5 tables are owner **read-only** for client keys; the backend
     service is the only writer.
   - `achievement_definitions` is read-only for any authenticated user.
   - Storage objects are readable only inside the owner's folder; direct client
     writes are denied.
   - Re-run `0001`-`0005` after upgrading an existing project to remove older
     owner-write policies; the scripts include `drop policy if exists` statements.

## 2. Backend (Render / Railway-style)

- Root directory: `backend`
- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers`
- Health check path: `/health`
- Python: 3.12 (see `render.yaml`)
- Run `alembic upgrade head` as a pre-deploy/release command or one-off job **before**
  routing traffic to the new version. Do not run it from multiple replicas concurrently
  without an advisory lock or a single release job.

Required production environment variables (see `backend/.env.example`):

| Variable | Value |
|---|---|
| `ENVIRONMENT` | `production` (disables `/docs` and `/openapi.json` unless `PUBLIC_API_DOCS=true`) |
| `CORS_ORIGINS` | Exact comma-separated frontend origin(s), e.g. `https://app.example.com` |
| `DATABASE_URL` | Supabase Postgres URL using `postgresql+psycopg://...`; use a pooler/direct URL as appropriate |
| `SUPABASE_URL` | `https://<project-ref>.supabase.co` |
| `SUPABASE_JWKS_URL` **or** `SUPABASE_JWT_SECRET` | New projects: JWKS URL (derived from `SUPABASE_URL`); legacy HS256 projects: JWT secret |
| `SUPABASE_JWT_AUDIENCE` | `authenticated` |
| `SUPABASE_JWT_ISSUER` | Optional explicit `iss`; derived as `<SUPABASE_URL>/auth/v1` when empty |
| `SUPABASE_SERVICE_ROLE_KEY` | Server-only service role key for private Storage |
| `SUPABASE_STORAGE_BUCKET` | `study-materials` (must match the private bucket and SQL) |
| `GEMINI_API_KEY` | Server-only Gemini key |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` (tested production model; `gemini-2.5-flash` was unavailable to the configured key) |
| `YOUTUBE_API_KEY` | Server-only YouTube Data API v3 key |
| `GOOGLE_BOOKS_API_KEY` | Optional; raises Google Books quota |
| `PUBLIC_API_DOCS` | Keep `false` in production unless intentionally exposing docs |

Notes:

- Requests authenticate with Bearer tokens; CORS does not allow browser credentials.
- Absolute request bodies are capped at `DOCUMENT_MAX_SIZE_MB + 1 MiB` (default 21 MiB);
  per-route upload validation still enforces `DOCUMENT_MAX_SIZE_MB`.
- JWT signature, expiry, audience and (when configured/derived) issuer are verified.
- Run a **single** API instance initially. The in-process limiter and background document
  processing are not shared across instances.
- On Render, `render.yaml` at the repository root defines the service. `autoDeploy` is
  disabled deliberately; trigger releases manually after migrations.

## 3. Frontend (Vercel / Netlify)

- Root directory: `frontend`
- Build command: `npm run build`
- Output directory: `dist`
- `frontend/vercel.json` and `frontend/netlify.toml` provide SPA rewrites and basic
  security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`).

Set these **public** build-time variables:

| Variable | Value |
|---|---|
| `VITE_SUPABASE_URL` | Supabase project URL |
| `VITE_SUPABASE_ANON_KEY` | Supabase anon public key (RLS-protected) |
| `VITE_API_BASE_URL` | `https://<api-host>/api/v1` |

Production builds must set `VITE_API_BASE_URL` to the deployed Render API URL (never
`localhost`); Vite bakes these variables in at build time, so redeploy the Vercel project
after changing them. Add the final Vercel production origin to the backend
`CORS_ORIGINS` variable on Render.

Never add `SUPABASE_SERVICE_ROLE_KEY`, `DATABASE_URL`, `GEMINI_API_KEY`,
`YOUTUBE_API_KEY`, `GOOGLE_BOOKS_API_KEY`, JWT secrets, or any other secret to frontend
variables. `VITE_*` values are public.

## 4. Post-deploy verification

1. `GET https://<api-host>/health` returns 200 with `database: connected`, `ai_configured` and
   `auth_configured` values matching the environment; `/docs` returns 404 in production.
2. CORS preflight from the production frontend origin succeeds; an unlisted origin is
   rejected. `Access-Control-Allow-Credentials` is absent.
3. Register, verify email (if enabled), sign in, complete onboarding, refresh the page
   and sign out.
4. With two real authenticated users, verify cross-user isolation through the API **and**
   run the Supabase RLS checks in `docs/PRODUCTION_READINESS.md`.
5. Upload a small text PDF/PPTX, wait for processing, ask a grounded question and open
   the citation. Confirm files are not publicly accessible.
6. Generate an assessment, submit answers, view results/gamification/insights and verify
   a study-plan item. Exercise a malformed AI/database failure path and confirm no raw
   errors or secrets are returned.
7. Check light/dark themes, mobile width, keyboard navigation, dialogs and reduced motion
   in a real browser.

## 5. Rollback and operations

- Keep the previous frontend deployment available for instant rollback.
- Database rollback: `alembic downgrade -1` only after confirming data impact; prefer
  restoring a snapshot for destructive incidents. Practice downgrade on a separate test
  database first.
- Rotate `GEMINI_API_KEY`, `YOUTUBE_API_KEY`, service-role keys and JWT secrets outside
  the repository. Never commit `.env` files.
- Logs include request ids and safe messages only; check provider logs for upstream
  status codes without copying API keys or full prompts into tickets.
