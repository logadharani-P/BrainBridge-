import { Link } from 'react-router-dom';
import {
  Award,
  CheckCircle2,
  ClipboardList,
  Flame,
  Gauge,
  Target,
  TrendingUp,
  Trophy,
} from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { Card, CardHeader } from '@/components/common/Card';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { CardSkeleton } from '@/components/common/Spinner';
import { useDashboard } from '@/hooks/useDashboard';
import type { TopicInsightOut } from '@/types/api';
import {
  TOPIC_STATUS_LABELS,
  TOPIC_STATUS_TONES,
  TREND_LABELS,
  formatAccuracy,
  formatPercentage,
} from '@/utils/learning';

function TopicRow({ topic }: { topic: TopicInsightOut }) {
  return (
    <li className="rounded-xl border border-border p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-sm font-semibold text-fg">{topic.topic}</span>
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={TOPIC_STATUS_TONES[topic.status]}>
            {TOPIC_STATUS_LABELS[topic.status]}
          </Badge>
          <span className="text-xs font-medium text-fg">
            {topic.accuracy != null && topic.graded >= 3
              ? formatAccuracy(topic.accuracy)
              : `${topic.graded} graded`}
          </span>
        </div>
      </div>
      <p className="mt-1 text-xs leading-relaxed text-muted">{topic.evidence_note}</p>
    </li>
  );
}

/**
 * Progress page: only real persisted data (profile completeness, selected
 * interests, assessment-derived insights and verified gamification summary).
 * Everything without evidence shows an honest empty state.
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

  const { profile, metrics, insights, gamification } = data;
  const overall = insights?.overall ?? null;
  const summary = gamification ?? null;
  const hasAssessmentData = Boolean(
    overall && overall.completed_attempts > 0 && insights,
  );

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-fg">My Progress</h1>
        <p className="mt-1 text-sm text-muted">
          A transparent view of what BrainBridge knows about your learning so far — only
          from real persisted profile, assessment and verified activity records.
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
          <div
            className="mt-3 h-2 overflow-hidden rounded-full bg-surface"
            role="progressbar"
            aria-label="Profile completeness"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={metrics.profile_completeness}
          >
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
          description="Strengths and gaps derived from your submitted answers, with evidence notes."
          action={
            <Link
              to="/study-plan"
              className="text-sm font-medium text-primary hover:underline"
            >
              Study plan
            </Link>
          }
        />
        {!insights || !overall || !hasAssessmentData ? (
          <EmptyState
            icon={TrendingUp}
            title="No assessment results yet"
            description="Overall performance, topic strengths, topics to revisit and repeated mistakes appear after you submit a real assessment. Nothing is inferred before graded answers exist."
            action={
              <Link
                to="/assessments"
                className="inline-flex items-center gap-1.5 rounded-xl bg-primary px-3.5 py-2 text-sm font-medium text-primary-fg transition-colors hover:bg-primary-hover"
              >
                <ClipboardList className="h-4 w-4" aria-hidden="true" />
                Take an assessment
              </Link>
            }
          />
        ) : (
          <div className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded-xl border border-border p-4">
                <p className="flex items-center gap-1.5 text-xs font-medium text-muted">
                  <Gauge className="h-4 w-4 text-primary" aria-hidden="true" />
                  Average score
                </p>
                <p className="mt-1 text-2xl font-semibold text-fg">
                  {formatPercentage(overall.average_percentage, 'Not scored yet')}
                </p>
                <p className="mt-0.5 text-xs text-muted">
                  {overall.completed_attempts} completed{' '}
                  {overall.completed_attempts === 1 ? 'attempt' : 'attempts'}
                </p>
              </div>
              <div className="rounded-xl border border-border p-4">
                <p className="flex items-center gap-1.5 text-xs font-medium text-muted">
                  <TrendingUp className="h-4 w-4 text-primary" aria-hidden="true" />
                  Latest score & trend
                </p>
                <p className="mt-1 text-2xl font-semibold text-fg">
                  {formatPercentage(overall.latest_percentage, 'Not scored yet')}
                </p>
                <p className="mt-0.5 text-xs text-muted">
                  {TREND_LABELS[overall.trend]}
                </p>
              </div>
              <div className="rounded-xl border border-border p-4">
                <p className="flex items-center gap-1.5 text-xs font-medium text-muted">
                  <Target className="h-4 w-4 text-primary" aria-hidden="true" />
                  Answer accuracy
                </p>
                <p className="mt-1 text-2xl font-semibold text-fg">
                  {formatAccuracy(overall.accuracy, 'Not enough graded answers')}
                </p>
                <p className="mt-0.5 text-xs text-muted">
                  {overall.total_correct}/{overall.total_answered} answered correct
                </p>
              </div>
              <div className="rounded-xl border border-border p-4">
                <p className="flex items-center gap-1.5 text-xs font-medium text-muted">
                  <CheckCircle2 className="h-4 w-4 text-success" aria-hidden="true" />
                  Best score
                </p>
                <p className="mt-1 text-2xl font-semibold text-fg">
                  {formatPercentage(overall.best_percentage, 'Not scored yet')}
                </p>
                <p className="mt-0.5 text-xs text-muted">
                  {overall.in_progress_attempts > 0
                    ? `${overall.in_progress_attempts} attempt in progress`
                    : 'Across submitted attempts'}
                </p>
              </div>
            </div>

            {insights.insufficient_data.length > 0 && (
              <p className="text-xs leading-relaxed text-muted">
                Not enough data yet for some analyses: {insights.insufficient_data.join(' ')}
              </p>
            )}

            <div className="grid gap-4 lg:grid-cols-2">
              <div>
                <h3 className="mb-2 text-sm font-semibold text-fg">Strongest topics</h3>
                {insights.strongest_topics.length === 0 ? (
                  <p className="rounded-xl border border-dashed border-border p-4 text-sm text-muted">
                    No topic has enough graded answers with 75% or higher accuracy to be
                    classified as a strength yet.
                  </p>
                ) : (
                  <ul className="space-y-2" aria-label="Progress strongest topics">
                    {insights.strongest_topics.map((topic) => (
                      <TopicRow key={topic.topic} topic={topic} />
                    ))}
                  </ul>
                )}
              </div>
              <div>
                <h3 className="mb-2 text-sm font-semibold text-fg">Topics to revisit</h3>
                {insights.topics_to_revisit.length === 0 ? (
                  <p className="rounded-xl border border-dashed border-border p-4 text-sm text-muted">
                    No topic is currently flagged for revision based on repeated
                    low-accuracy evidence.
                  </p>
                ) : (
                  <ul className="space-y-2" aria-label="Progress topics to revisit">
                    {insights.topics_to_revisit.map((topic) => (
                      <TopicRow key={topic.topic} topic={topic} />
                    ))}
                  </ul>
                )}
              </div>
            </div>

            <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
              <Link
                to="/study-plan"
                className="font-medium text-primary hover:underline"
              >
                View recommendations and study plan
              </Link>
              <Link
                to="/assessments"
                className="font-medium text-primary hover:underline"
              >
                Practise with a new assessment
              </Link>
            </div>
          </div>
        )}
      </Card>

      <Card>
        <CardHeader
          title="XP, streaks and badges"
          description="Earned only from verified completed learning events and confirmed on the server."
          action={
            <Link
              to="/gamification"
              className="text-sm font-medium text-primary hover:underline"
            >
              Open gamification
            </Link>
          }
        />
        {!summary ? (
          <p className="text-sm leading-relaxed text-muted">
            No XP, streak or achievement records are available yet. They begin once
            verified learning activities are completed.
          </p>
        ) : (
          <>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded-xl border border-border p-4">
                <p className="flex items-center gap-1.5 text-xs font-medium text-muted">
                  <Trophy className="h-4 w-4 text-primary" aria-hidden="true" />
                  Level {summary.level.level}
                </p>
                <p className="mt-1 text-sm font-semibold text-fg">
                  {summary.level.title}
                </p>
                <p className="mt-0.5 text-xs text-muted">
                  {summary.total_xp.toLocaleString()} XP total
                </p>
              </div>
              <div className="rounded-xl border border-border p-4">
                <p className="flex items-center gap-1.5 text-xs font-medium text-muted">
                  <Flame className="h-4 w-4 text-warning" aria-hidden="true" />
                  Current streak
                </p>
                <p className="mt-1 text-lg font-semibold text-fg">
                  {summary.current_streak}{' '}
                  {summary.current_streak === 1 ? 'day' : 'days'}
                </p>
                <p className="mt-0.5 text-xs text-muted">
                  {summary.current_streak === 0
                    ? 'No active streak yet.'
                    : 'Consecutive verified UTC days.'}
                </p>
              </div>
              <div className="rounded-xl border border-border p-4">
                <p className="flex items-center gap-1.5 text-xs font-medium text-muted">
                  <Award className="h-4 w-4 text-primary" aria-hidden="true" />
                  Best streak
                </p>
                <p className="mt-1 text-lg font-semibold text-fg">
                  {summary.best_streak} {summary.best_streak === 1 ? 'day' : 'days'}
                </p>
                <p className="mt-0.5 text-xs text-muted">Longest verified run.</p>
              </div>
              <div className="rounded-xl border border-border p-4">
                <p className="flex items-center gap-1.5 text-xs font-medium text-muted">
                  <Award className="h-4 w-4 text-success" aria-hidden="true" />
                  Badges earned
                </p>
                <p className="mt-1 text-lg font-semibold text-fg">
                  {summary.badges_earned} / {summary.badges_total}
                </p>
                <p className="mt-0.5 text-xs text-muted">
                  {summary.badges_earned === 0
                    ? 'No badges unlocked yet.'
                    : 'Verified achievements.'}
                </p>
              </div>
            </div>
            {summary.total_xp === 0 &&
              summary.best_streak === 0 &&
              summary.badges_earned === 0 && (
                <p className="mt-3 text-xs leading-relaxed text-muted">
                  No XP, streak or badge records yet. Submit an assessment to start earning
                  verified rewards.
                </p>
              )}
          </>
        )}
      </Card>
    </div>
  );
}
