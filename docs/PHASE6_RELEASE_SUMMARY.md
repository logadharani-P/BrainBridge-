# Phase 6 Release Summary

**Release status: `Production configuration prepared — deployment, Supabase PostgreSQL/RLS/Storage and browser E2E pending`**

This phase was a repository-wide integration, security, reliability, accessibility,
database/RLS, deployment-readiness and quality review of Phases 1-5. It did not rebuild
existing features and did not commit, push, deploy, create paid resources or touch a
production database.

> **Post-Phase-6 verification update (2026-12-22):** live Gemini
> (`gemini-3.5-flash-lite` + `gemini-embedding-001`), YouTube Data API v3, Open Library
> and Google Books → Open Library fallback calls were verified with local backend
> credentials using a disposable in-memory SQLite probe. Supabase auth settings/JWKS
> reachability was verified. Direct Google Books remains upstream-blocked (403 with the
> configured key, 429 quota exhaustion without it). PostgreSQL migration execution,
> two-user RLS/Storage checks, real-browser E2E and deployment remain open; see
> `docs/PRODUCTION_READINESS.md` for the current checklist.

## Fixed during Phase 6

### Security and backend hardening
- **JWT issuer validation**: `SUPABASE_JWT_ISSUER` is supported and derived from
  `SUPABASE_URL` (`/auth/v1`) when omitted; `iss` is required and verified when derived
  or configured. Signature, expiry and audience checks remain in place.
- **CORS**: browser credentials disabled (`allow_credentials=False`) because the API
  uses Bearer tokens only.
- **Request-size cap**: new `RequestSizeLimitMiddleware` rejects oversized bodies
  (including chunked bodies without `Content-Length`) with the standard safe `413`
  error envelope, sized above the document upload cap.
- **Rate-limiter memory bound**: stale client buckets are pruned periodically; the
  singleton limitation remains documented.
- **Production API docs**: `/docs` and `/openapi.json` are disabled when
  `ENVIRONMENT=production` unless `PUBLIC_API_DOCS=true`.
- **Document processing defense in depth**: the pipeline re-verifies that the stored
  object path matches the document owner and id before downloading; tampered paths fail
  with `invalid_document` and never fetch another student's object.
- **RLS hardening**: `0001`-`0005` SQL policies now make all Phase 1-5 tables read-only
  for authenticated clients (the backend remains the only writer), including profiles,
  interests, study-plan items and assessments, removing direct-client tampering paths.
  Old owner-write policies are dropped for upgraded projects. The new-user profile
  trigger still runs as a security-definer function. Storage remains private and
  read-only for the owner folder.

### Frontend reliability, performance and accessibility
- **Route code splitting**: all protected pages are lazy-loaded with Suspense fallbacks;
  Vite manual chunks split React, Supabase, React Query, router, icons and Framer
  Motion. Initial JS dropped from ~983 kB to a ~144 kB main chunk plus cacheable vendor
  chunks, and the >500 kB warning is gone (largest vendor chunk ~233 kB).
- **Accessibility**: shared `useFocusTrap` hook provides focus containment, Escape close
  and focus restoration for the mobile navigation, assistant mobile conversation drawer,
  assessment submit-confirmation dialog and document delete confirmation; Framer Motion
  animations respect `useReducedMotion`.
- Verified no direct browser database/storage access; Supabase is auth-only.

## Verified locally
- Backend full pytest suite (including new regression tests for JWT issuer, CORS,
  request-size limits and tampered storage paths), `pip check`.
- Alembic `upgrade head`, `alembic check`, `downgrade base` on an isolated SQLite file.
- Frontend typecheck, full Vitest suite and production build.
- Secrets/artifact scan: no real keys, tracked `.env` files, DB files, `dist/` or
  `node_modules/` tracked; env files ignored by git.

## Not verified as of 2026-12-22 (requires external environment/approval)
- Live Supabase PostgreSQL migration chain, `pgvector`, constraints/indexes and rollback
  on a separate test database (`DATABASE_URL` is absent; offline PostgreSQL DDL
  generation and SQLite chain checks passed).
- Two-user RLS execution for all Phase 1-5 tables and Storage policies on a real
  Supabase project, plus live Storage upload/download/delete (`SUPABASE_SERVICE_ROLE_KEY`
  is absent and the private bucket is not confirmed).
- Live Supabase Auth sign-in/session-expiry with a real user token (JWKS/auth settings
  reachability was verified).
- Human-reviewed grading-quality sample and live provider failure-mode drills (live
  Gemini happy paths were verified).
- Direct Google Books success (upstream 403 with key / 429 without key); the Open
  Library fallback was verified live.
- Real browser E2E of the full student journey, responsive/theme checks, keyboard and
  screen-reader passes.
- Actual hosting deployment on Vercel/Netlify and Render/Railway, and post-deploy smoke
  checks.

## Documentation and preview deployment assets
- `docs/DEPLOYMENT.md` - setup, environment variables, hosting steps, verification and
  rollback.
- `docs/PRODUCTION_READINESS.md` - production-readiness checklist, localization plan and
  external verification suite.
- `render.yaml`, `frontend/vercel.json`, `frontend/netlify.toml` - preview configs; no
  deployment was performed.
- `README.md`, `docs/ARCHITECTURE.md`, `docs/BUILD_STATUS.md`,
  `docs/IMPLEMENTATION_PLAN.md` updated with Phase 6 state.

## Localization decision
The frontend remains **English-only** in this release. `en`/`ta` affects AI-generated
content only. Full Tamil UI localization is deferred to a post-release workstream using
a typed i18n framework (`react-i18next`), locale-aware formatting and bilingual QA, to
avoid destabilizing this release.
