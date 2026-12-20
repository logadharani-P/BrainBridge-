import { Link } from 'react-router-dom';
import { ArrowRight } from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { NAV_ITEMS } from '@/routes/navigation';
import type { Profile } from '@/types/api';

export function WelcomeHeader({ profile }: { profile: Profile }) {
  const firstName = profile.full_name?.trim().split(/\s+/)[0] ?? 'there';

  const details = [
    profile.programme,
    profile.current_year ? `Year ${profile.current_year}` : null,
    profile.current_semester ? `Semester ${profile.current_semester}` : null,
  ].filter(Boolean);

  return (
    <section className="surface-card relative overflow-hidden p-6 sm:p-7">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <p className="text-sm font-medium text-primary">Welcome back</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-fg sm:text-3xl">
            Hello, {firstName}
          </h1>
          <p className="mt-2 max-w-xl text-sm leading-relaxed text-muted">
            {details.length > 0
              ? details.join(' · ')
              : 'Keep your profile up to date so explanations match your course.'}
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Badge tone="primary">
              {profile.preferred_language === 'ta' ? 'Explanations in Tamil' : 'Explanations in English'}
            </Badge>
            {profile.learning_style && (
              <Badge tone="neutral">
                {profile.learning_style.replace('_', ' & ')} learner
              </Badge>
            )}
          </div>
        </div>

        <Link
          to="/profile"
          className="inline-flex shrink-0 items-center gap-1.5 self-start rounded-xl border border-border bg-card px-3.5 py-2 text-sm font-medium text-fg transition-colors hover:bg-surface"
        >
          Edit profile
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </Link>
      </div>
    </section>
  );
}

export function QuickAccessGrid() {
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
      {NAV_ITEMS.filter((item) => item.to !== '/' && item.to !== '/profile' && item.to !== '/settings').map(
        (item) => {
          const Icon = item.icon;
          return (
            <Link
              key={item.to}
              to={item.to}
              className="group surface-card flex flex-col gap-2 p-4 transition-colors hover:border-primary/40 hover:bg-surface/60"
            >
              <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-primary/10 text-primary">
                <Icon className="h-[18px] w-[18px]" aria-hidden="true" />
              </span>
              <span className="text-sm font-medium leading-snug text-fg">{item.label}</span>
              {item.phase && (
                <span className="text-[11px] font-medium text-muted">{item.phase}</span>
              )}
            </Link>
          );
        },
      )}
    </div>
  );
}
