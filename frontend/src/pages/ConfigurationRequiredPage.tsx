import { KeyRound, ServerCrash } from 'lucide-react';

/**
 * Shown when the Supabase public browser credentials are absent. Without them
 * the app cannot sign anyone in, and it deliberately does not fake a session.
 */
export function ConfigurationRequiredPage() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-bg px-4 py-10">
      <div className="w-full max-w-xl">
        <div className="mb-6 flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary text-sm font-bold text-primary-fg">
            B
          </span>
          <span className="text-lg font-semibold tracking-tight text-fg">BrainBridge</span>
        </div>

        <div className="surface-card p-6 sm:p-8">
          <span className="mb-4 inline-flex h-11 w-11 items-center justify-center rounded-full bg-warning/10 text-warning">
            <KeyRound className="h-5 w-5" aria-hidden="true" />
          </span>
          <h1 className="text-xl font-semibold tracking-tight text-fg">
            Supabase authentication needs to be configured
          </h1>
          <p className="mt-2 text-sm leading-relaxed text-muted">
            BrainBridge uses Supabase Auth for student accounts. This build cannot
            sign anyone in until the frontend environment points at a Supabase project.
            No demo account or simulated session is shown in its place.
          </p>

          <div className="mt-5 rounded-xl border border-border bg-surface p-4">
            <p className="text-sm font-medium text-fg">
              1. Create <code className="rounded bg-card px-1 py-0.5 text-xs">frontend/.env</code>{' '}
              from <code className="rounded bg-card px-1 py-0.5 text-xs">frontend/.env.example</code>
            </p>
            <p className="mt-2 text-sm font-medium text-fg">2. Set both values:</p>
            <pre className="mt-2 overflow-x-auto rounded-lg bg-card p-3 text-xs text-fg">
{`VITE_SUPABASE_URL=https://<your-project-ref>.supabase.co
VITE_SUPABASE_ANON_KEY=<your anon public key>
VITE_API_BASE_URL=http://localhost:8000/api/v1`}
            </pre>
            <p className="mt-3 text-xs text-muted">
              Find both values in Supabase Dashboard → Project Settings → API. Only the anon
              public key belongs in the browser; never place the service-role key here.
            </p>
          </div>

          <div className="mt-5 flex items-start gap-3 rounded-xl border border-border p-4">
            <ServerCrash className="mt-0.5 h-5 w-5 shrink-0 text-muted" aria-hidden="true" />
            <p className="text-sm text-muted">
              The backend also needs Supabase credentials to verify access tokens. See{' '}
              <code className="rounded bg-surface px-1 py-0.5 text-xs">backend/.env.example</code>{' '}
              and the root <code className="rounded bg-surface px-1 py-0.5 text-xs">README.md</code>.
            </p>
          </div>

          <p className="mt-5 text-xs text-muted">
            After editing <code className="rounded bg-surface px-1 py-0.5">frontend/.env</code>,
            restart the Vite dev server (or rebuild) so the new values are picked up.
          </p>
        </div>
      </div>
    </div>
  );
}
