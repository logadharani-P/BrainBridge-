import { Link } from 'react-router-dom';
import { TrendingUp } from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { Card, CardHeader } from '@/components/common/Card';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { CardSkeleton } from '@/components/common/Spinner';
import { useDashboard } from '@/hooks/useDashboard';

/**
 * Progress page for Phase 1: shows only what currently exists as real data
 * (profile completeness and selected interests) and clearly flags which
 * progress metrics will appear after assessments are introduced.
 */
export function ProgressPage() {
  const { data, isLoading, isError, error, refetch } = useDashboard();

  if (isLoading) {
    return (
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <CardSkeleton />
        <CardSkeleton />
        <CardSkeleton />
      </div>
    );
  }

  if (isError || !data) {
    return (
      <ErrorState
        title="We couldn't load your progress"
        message={
          error instanceof Error ? error.message : 'The BrainBridge API did not respond.'
        }
        onRetry={() => void refetch()}
      />
    );
  }

  const { profile, metrics } = data;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-fg">My Progress</h1>
        <p className="mt-1 text-sm text-muted">
          A transparent view of what BrainBridge knows about your learning so far.
        </p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <Card>
          <CardHeader
            title="Profile completeness"
            description="Share of onboarding information you have provided."
          />
          <p className="text-3xl font-semibold tracking-tight text-fg">
            {metrics.profile_completeness}%
          </p>
          <div className="mt-3 h-2 overflow-hidden rounded-full bg-surface">
            <div
              className="h-full rounded-full bg-primary"
              style={{ width: `${metrics.profile_completeness}%` }}
            />
          </div>
          <p className="mt-3 text-sm text-muted">
            {metrics.profile_completeness === 100
              ? 'Everything required for personalisation is filled in.'
              : 'Finish your onboarding details to reach 100%.'}
          </p>
        </Card>

        <Card>
          <CardHeader title="Selected interests" description="Topics that drive recommendations." />
          {profile.interests.length > 0 ? (
            <div className="flex flex-wrap gap-2">
              {profile.interests.map((interest) => (
                <Badge key={interest.id} tone="primary">
                  {interest.category}
                </Badge>
              ))}
            </div>
          ) : (
            <p className="text-sm text-muted">No interests selected yet.</p>
          )}
        </Card>
      </div>

      <Card>
        <CardHeader
          title="Assessment-based topic performance"
          description="Strengths and gaps derived from your submitted answers."
        />
        <EmptyState
          icon={TrendingUp}
          title="No assessment results yet"
          description="Weekly assessments and topic-level scores are implemented in Phase 4. Until you have submitted answers, there is no performance data to display."
          action={
            <Link
              to="/profile"
              className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-card px-3.5 py-2 text-sm font-medium text-fg transition-colors hover:bg-surface"
            >
              Review your profile
            </Link>
          }
        />
      </Card>
    </div>
  );
}
