import { Link } from 'react-router-dom';
import {
  Activity,
  Award,
  BookOpen,
  CalendarClock,
  CircleUserRound,
  ClipboardCheck,
  Flame,
  Gauge,
  Sparkles,
  Target,
} from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { Card, CardHeader } from '@/components/common/Card';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { CardSkeleton } from '@/components/common/Spinner';
import { MetricCard } from '@/components/dashboard/MetricCard';
import { QuickAccessGrid, WelcomeHeader } from '@/components/dashboard/WelcomeHeader';
import { useDashboard } from '@/hooks/useDashboard';

/**
 * The dashboard renders ONLY values present in the authenticated student's own
 * records. Features that have no data yet show an explicit empty state instead
 * of zeros presented as achievement or invented streaks/XP.
 */
export function DashboardPage() {
  const { data, isLoading, isError, error, refetch } = useDashboard();

  if (isLoading) {
    return (
      <div className="space-y-6" aria-busy="true">
        <div className="surface-card h-40 animate-pulse" />
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <CardSkeleton />
          <CardSkeleton />
          <CardSkeleton />
        </div>
      </div>
    );
  }

  if (isError || !data) {
    return (
      <ErrorState
        title="We couldn't load your dashboard"
        message={
          error instanceof Error
            ? error.message
            : 'The BrainBridge API did not respond. Check that the backend is running.'
        }
        onRetry={() => void refetch()}
      />
    );
  }

  const { profile, metrics } = data;

  return (
    <div className="space-y-6">
      <WelcomeHeader profile={profile} />

      <section aria-labelledby="overview-heading">
        <h2 id="overview-heading" className="mb-3 text-sm font-semibold uppercase tracking-wide text-muted">
          Your profile at a glance
        </h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <MetricCard
            label="Profile completeness"
            value={`${metrics.profile_completeness}%`}
            hint={
              metrics.profile_completeness === 100
                ? 'All onboarding details are filled in.'
                : 'Complete your onboarding fields to finish your profile.'
            }
            progress={metrics.profile_completeness}
            icon={<Gauge className="h-[18px] w-[18px]" aria-hidden="true" />}
          />
          <MetricCard
            label="Learning interests"
            value={String(metrics.interests_count)}
            hint={
              metrics.interests_count === 0
                ? 'No interests selected yet.'
                : 'Interests you chose during onboarding.'
            }
            icon={<Sparkles className="h-[18px] w-[18px]" aria-hidden="true" />}
          />
          <MetricCard
            label="Member since"
            value={metrics.member_since_days === 0 ? 'Today' : `${metrics.member_since_days} day${metrics.member_since_days === 1 ? '' : 's'}`}
            hint="Counted from the day your BrainBridge profile was created."
            icon={<CalendarClock className="h-[18px] w-[18px]" aria-hidden="true" />}
          />
        </div>
      </section>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader
            title="Continue learning"
            description="Pick up where your most recent study session ended."
          />
          <EmptyState
            icon={BookOpen}
            title="No study activity yet"
            description="Nothing has been recorded for your account. As you upload study materials, use the AI assistant, and complete assessments, your latest work will appear here."
            action={
              <Link
                to="/assistant"
                className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-card px-3.5 py-2 text-sm font-medium text-fg transition-colors hover:bg-surface"
              >
                Explore the AI Assistant
              </Link>
            }
          />
        </Card>

        <Card>
          <CardHeader
            title="Your learning focus"
            description="Based on the interests you selected."
          />
          {profile.interests.length > 0 ? (
            <div className="flex flex-wrap gap-2">
              {profile.interests.map((interest) => (
                <Badge key={interest.id} tone="primary">
                  {interest.category}
                </Badge>
              ))}
            </div>
          ) : (
            <EmptyState
              compact
              icon={Sparkles}
              title="No interests selected"
              description="Add interests in your profile so recommendations can be relevant."
            />
          )}
          <Link
            to="/profile"
            className="mt-4 inline-block text-sm font-medium text-primary hover:underline"
          >
            Manage interests
          </Link>
        </Card>
      </div>

      <section aria-labelledby="progress-heading" className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader
            title="Weekly learning progress"
            description="Your activity and study-time trend across the week."
          />
          <EmptyState
            icon={Activity}
            title="Not enough activity to chart"
            description="A study trend needs recorded learning activity from at least one session. There is none for this account yet."
          />
        </Card>

        <Card>
          <CardHeader
            title="XP, streaks & achievements"
            description="Earned only from completed learning events."
          />
          <div className="grid gap-3 sm:grid-cols-3">
            {[
              { icon: Flame, label: 'Streak', value: '—' },
              { icon: Award, label: 'XP', value: '—' },
              { icon: Target, label: 'Badges', value: '—' },
            ].map((stat) => {
              const Icon = stat.icon;
              return (
                <div
                  key={stat.label}
                  className="rounded-xl border border-dashed border-border p-3 text-center"
                >
                  <Icon className="mx-auto h-5 w-5 text-muted" aria-hidden="true" />
                  <p className="mt-1.5 text-lg font-semibold text-fg">{stat.value}</p>
                  <p className="text-xs text-muted">{stat.label}</p>
                </div>
              );
            })}
          </div>
          <p className="mt-3 text-xs leading-relaxed text-muted">
            No values are shown yet because XP, streak, and achievement records begin once
            assessments and gamified activities are available. Nothing is estimated.
          </p>
        </Card>
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader
            title="Weak topic indicators"
            description="Topics that need more attention, based on assessment answers."
          />
          <EmptyState
            icon={Target}
            title="Available after your first assessment"
            description="Topic-level strengths and gaps are calculated from your real answers, so none can be shown yet."
            action={
              <Link
                to="/assessments"
                className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-card px-3.5 py-2 text-sm font-medium text-fg transition-colors hover:bg-surface"
              >
                <ClipboardCheck className="h-4 w-4" aria-hidden="true" />
                View weekly assessments
              </Link>
            }
          />
        </Card>

        <Card>
          <CardHeader
            title="Recommended resources"
            description="Explained suggestions grounded in your results and interests."
          />
          <EmptyState
            icon={CircleUserRound}
            title="No recommendations yet"
            description="BrainBridge only recommends resources when it has a real reason — your assessment results or uploaded materials. Keep studying and they will appear here."
            action={
              <Link
                to="/books"
                className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-card px-3.5 py-2 text-sm font-medium text-fg transition-colors hover:bg-surface"
              >
                Browse the resource library
              </Link>
            }
          />
        </Card>
      </div>

      <section aria-labelledby="quick-access-heading">
        <h2
          id="quick-access-heading"
          className="mb-3 text-sm font-semibold uppercase tracking-wide text-muted"
        >
          Quick access
        </h2>
        <QuickAccessGrid />
      </section>
    </div>
  );
}
