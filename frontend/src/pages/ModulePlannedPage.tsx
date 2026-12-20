import type { LucideIcon } from 'lucide-react';
import { ArrowLeft, Construction } from 'lucide-react';
import { Link } from 'react-router-dom';

import { Badge } from '@/components/common/Badge';
import { Card } from '@/components/common/Card';

interface ModulePlannedPageProps {
  title: string;
  phase: string;
  icon: LucideIcon;
  summary: string;
  planned: string[];
  requires?: string[];
}

/**
 * Honest state for a product module whose implementation belongs to a later
 * phase. It explains what will exist and what credentials are needed; it does
 * not render dead buttons or simulated results.
 */
export function ModulePlannedPage({
  title,
  phase,
  icon: Icon,
  summary,
  planned,
  requires,
}: ModulePlannedPageProps) {
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-primary/10 text-primary">
          <Icon className="h-5 w-5" aria-hidden="true" />
        </span>
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-fg">{title}</h1>
          <p className="mt-0.5 text-sm text-muted">{summary}</p>
        </div>
      </div>

      <Card>
        <div className="flex items-start gap-3">
          <Construction className="mt-0.5 h-5 w-5 shrink-0 text-warning" aria-hidden="true" />
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-base font-semibold text-fg">Not available yet</h2>
              <Badge tone="warning">Planned for {phase}</Badge>
            </div>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              This module is part of the BrainBridge build but has not been implemented in
              this phase. Nothing is shown here because no real data exists for it yet —
              BrainBridge does not present simulated results or placeholder content.
            </p>
          </div>
        </div>

        <div className="mt-5 grid gap-5 sm:grid-cols-2">
          <div>
            <h3 className="text-sm font-semibold text-fg">What this module will do</h3>
            <ul className="mt-2 space-y-1.5 text-sm text-muted">
              {planned.map((item) => (
                <li key={item} className="flex gap-2">
                  <span className="mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full bg-primary" aria-hidden="true" />
                  {item}
                </li>
              ))}
            </ul>
          </div>

          {requires && requires.length > 0 && (
            <div>
              <h3 className="text-sm font-semibold text-fg">Server configuration required</h3>
              <ul className="mt-2 space-y-1.5 text-sm text-muted">
                {requires.map((item) => (
                  <li key={item}>
                    <code className="rounded bg-surface px-1.5 py-0.5 text-xs">{item}</code>
                  </li>
                ))}
              </ul>
              <p className="mt-2 text-xs text-muted">
                See the root README.md for setup instructions.
              </p>
            </div>
          )}
        </div>
      </Card>

      <Link
        to="/"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-primary hover:underline"
      >
        <ArrowLeft className="h-4 w-4" aria-hidden="true" />
        Back to dashboard
      </Link>
    </div>
  );
}
