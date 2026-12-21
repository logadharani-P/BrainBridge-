import { Link } from 'react-router-dom';
import {
  Award,
  CalendarClock,
  CheckCircle2,
  ClipboardCheck,
  ClipboardList,
  Compass,
  Flame,
  Gauge,
  History,
  ListChecks,
  Sparkles,
  Target,
  TrendingUp,
  Trophy,
} from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { Card, CardHeader } from '@/components/common/Card';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { CardSkeleton } from '@/components/common/Spinner';
import { MetricCard } from '@/components/dashboard/MetricCard';
import { QuickAccessGrid, WelcomeHeader } from '@/components/dashboard/WelcomeHeader';
import { RecommendationCard } from '@/components/learning/RecommendationCard';
import { useDashboard } from '@/hooks/useDashboard';
import type { TopicInsightOut } from '@/types/api';
import {
  ATTEMPT_STATUS_LABELS,
  TOPIC_STATUS_LABELS,
  TOPIC_STATUS_TONES,
  TREND_LABELS,
  formatAccuracy,
  formatPercentage,
  formatUtcDate,
} from '@/utils/learning';
import { formatDateTime } from '@/utils/resources';

function DashboardTopicList({
  topics,
  emptyTitle,
  emptyDescription,
  label,
}: {
  topics: TopicInsightOut[];
  emptyTitle: string;
  emptyDescription: string;
  label: string;
}) {
  if (topics.length === 0) {
    return (
      <EmptyState
        compact
        icon={Target}
        title={emptyTitle}
        description={emptyDescription}
      />
    );
  }

  return (
    <ul className="space-y-2.5" aria-label={label}>
      {topics.map((topic) => (
        <li key={topic.topic} className="rounded-xl border border-border p-3">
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
          <p className="mt-1 text-xs leading-relaxed text-muted">
            {topic.evidence_note}
          </p>
        </li>
      ))}
    </ul>
  );
}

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

  const { profile, metrics, gamification, insights } = data;
  const overall = insights?.overall ?? null;
  const summary = gamification ?? null;
  const hasAssessmentData = Boolean(
    overall && overall.completed_attempts > 0 && insights,
  );

  return (
    <div className="space-y-6">
      <WelcomeHeader profile={profile} />

      <section aria-labelledby="overview-heading">
        <h2
          id="overview-heading"
          className="mb-3 text-sm font-semibold uppercase tracking-wide text-muted"
        >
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
            value={
              metrics.member_since_days === 0
                ? 'Today'
                : `${metrics.member_since_days} day${
                    metrics.member_since_days === 1 ? '' : 's'
                  }`
            }
            hint="Counted from the day your BrainBridge profile was created."
            icon={<CalendarClock className="h-[18px] w-[18px]" aria-hidden="true" />}
          />
        </div>
      </section>

      <section aria-labelledby="assessment-performance-heading" className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2
            id="assessment-performance-heading"
            className="text-sm font-semibold uppercase tracking-wide text-muted"
          >
            Assessment performance
          </h2>
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
            <Link
              to="/assessments"
              className="font-medium text-primary hover:underline"
            >
              Open assessments
            </Link>
            <Link
              to="/study-plan"
              className="font-medium text-primary hover:underline"
            >
              Study plan & insights
            </Link>
          </div>
        </div>

        {!insights || !overall ? (
          <Card>
            <EmptyState
              icon={ClipboardCheck}
              title="Assessment performance is not available yet"
              description="Your overall score, topic strengths, topics to revisit and recent attempts will appear here after real assessment activity is stored for your profile."
              action={
                <Link
                  to="/assessments"
                  className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-card px-3.5 py-2 text-sm font-medium text-fg transition-colors hover:bg-surface"
                >
                  <ClipboardList className="h-4 w-4" aria-hidden="true" />
                  View weekly assessments
                </Link>
              }
            />
          </Card>
        ) : (
          <>
            {!hasAssessmentData && (
              <Card>
                <EmptyState
                  icon={ClipboardCheck}
                  title="No submitted assessment results yet"
                  description="Scores, topic-level performance and trend analysis are calculated only from submitted attempts. Nothing is estimated before your first submission."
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
              </Card>
            )}

            {hasAssessmentData && (
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <MetricCard
                label="Overall average"
                value={formatPercentage(overall.average_percentage, 'Not scored yet')}
                hint={`${overall.completed_attempts} completed ${
                  overall.completed_attempts === 1 ? 'attempt' : 'attempts'
                } · Best ${formatPercentage(overall.best_percentage, 'not scored')}`}
                icon={<Gauge className="h-[18px] w-[18px]" aria-hidden="true" />}
              />
              <MetricCard
                label="Latest score"
                value={formatPercentage(overall.latest_percentage, 'Not scored yet')}
                hint={`Trend: ${TREND_LABELS[overall.trend]}${
                  overall.trend_delta_points != null
                    ? ` (${overall.trend_delta_points > 0 ? '+' : ''}${
                        Math.round(overall.trend_delta_points * 100) / 100
                      } points)`
                    : ''
                }`}
                icon={<TrendingUp className="h-[18px] w-[18px]" aria-hidden="true" />}
              />
              <MetricCard
                label="Answer accuracy"
                value={formatAccuracy(overall.accuracy, 'Not enough graded answers')}
                hint={`${overall.total_correct} correct of ${overall.total_answered} answered${
                  overall.total_needs_review > 0
                    ? ` · ${overall.total_needs_review} needs review`
                    : ''
                }`}
                icon={<Target className="h-[18px] w-[18px]" aria-hidden="true" />}
              />
              <MetricCard
                label="Completed attempts"
                value={String(overall.completed_attempts)}
                hint={
                  overall.in_progress_attempts > 0
                    ? `${overall.in_progress_attempts} in progress · ${overall.total_attempts} total started`
                    : `${overall.total_attempts} total ${
                        overall.total_attempts === 1 ? 'attempt' : 'attempts'
                      } started`
                }
                icon={<CheckCircle2 className="h-[18px] w-[18px]" aria-hidden="true" />}
              />
              </div>
            )}

            {(hasAssessmentData ||
              insights.recent_attempts.length > 0 ||
              insights.suggested_next_activity) && (
            <div className="grid gap-6 lg:grid-cols-3">
              <Card className="lg:col-span-2">
                <CardHeader
                  title="Recent activity"
                  description="Your latest assessment attempts, including any still in progress."
                />
                {insights.recent_attempts.length === 0 ? (
                  <EmptyState
                    compact
                    icon={History}
                    title="No recent assessment activity"
                    description="Start an assessment and your attempts will appear here."
                  />
                ) : (
                  <ul className="space-y-2.5" aria-label="Recent assessment activity">
                    {insights.recent_attempts.map((attempt) => {
                      const submitted = attempt.status === 'submitted';
                      return (
                        <li
                          key={attempt.attempt_id}
                          className="flex flex-col gap-2 rounded-xl border border-border p-3.5 sm:flex-row sm:items-center sm:justify-between"
                        >
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-2">
                              <Badge tone={submitted ? 'success' : 'warning'}>
                                {ATTEMPT_STATUS_LABELS[attempt.status]}
                              </Badge>
                              <span className="text-sm font-medium text-fg">
                                {attempt.percentage != null
                                  ? formatPercentage(attempt.percentage)
                                  : submitted
                                    ? 'Pending review'
                                    : 'Not submitted yet'}
                              </span>
                            </div>
                            <p className="mt-1 truncate text-sm font-medium text-fg">
                              {attempt.assessment_title}
                            </p>
                            <p className="mt-0.5 text-xs text-muted">
                              {submitted && attempt.submitted_at
                                ? `Submitted ${formatDateTime(attempt.submitted_at)}`
                                : 'Attempt in progress'}
                            </p>
                          </div>
                          <Link
                            to={
                              submitted
                                ? `/assessments/${attempt.assessment_id}/results/${attempt.attempt_id}`
                                : `/assessments/${attempt.assessment_id}?attempt=${attempt.attempt_id}`
                            }
                            className="inline-flex shrink-0 items-center gap-1.5 self-start rounded-lg border border-border bg-card px-3 py-1.5 text-xs font-medium text-fg transition-colors hover:bg-surface sm:self-auto"
                            aria-label={
                              submitted
                                ? `View results for ${attempt.assessment_title}`
                                : `Resume attempt for ${attempt.assessment_title}`
                            }
                          >
                            {submitted ? 'View results' : 'Resume attempt'}
                          </Link>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </Card>

              <Card>
                <CardHeader
                  title="Suggested next activity"
                  description="Grounded in your real performance, gaps and history."
                />
                {insights.suggested_next_activity ? (
                  <RecommendationCard
                    recommendation={insights.suggested_next_activity}
                    compact
                  />
                ) : (
                  <EmptyState
                    compact
                    icon={Compass}
                    title="No suggestion yet"
                    description="Recommendations appear once there is real assessment activity or another verified signal."
                  />
                )}
                <Link
                  to="/study-plan"
                  className="mt-4 inline-flex items-center gap-1.5 text-sm font-medium text-primary hover:underline"
                >
                  <Compass className="h-4 w-4" aria-hidden="true" />
                  See all insights and recommendations
                </Link>
              </Card>
            </div>
            )}

            {hasAssessmentData && (
              <>
                <div className="grid gap-6 lg:grid-cols-2">
                  <Card>
                    <CardHeader
                      title="Strongest topics"
                      description="Topics with at least 3 graded answers and 75% or higher accuracy."
                    />
                    <DashboardTopicList
                      topics={insights.strongest_topics}
                      label="Strongest topics"
                      emptyTitle="No strongest topics yet"
                      emptyDescription="A topic becomes a strength only after enough graded answers show consistently high accuracy."
                    />
                  </Card>

                  <Card>
                    <CardHeader
                      title="Topics to revisit"
                      description="Topics needing focused practice based on repeated low accuracy — not a single low score."
                    />
                    <DashboardTopicList
                      topics={insights.topics_to_revisit}
                      label="Topics to revisit"
                      emptyTitle="No topics flagged for revision"
                      emptyDescription="No topic currently has enough low-accuracy evidence across multiple assessments to be flagged."
                    />
                    {insights.repeated_mistakes_count > 0 && (
                      <p className="mt-3 text-xs leading-relaxed text-muted">
                        {insights.repeated_mistakes_count} repeated-mistake{' '}
                        {insights.repeated_mistakes_count === 1 ? 'topic' : 'topics'}{' '}
                        detected from answers missed across multiple assessments.
                      </p>
                    )}
                  </Card>
                </div>

                {insights.insufficient_data.length > 0 && (
                  <p className="text-xs leading-relaxed text-muted">
                    Not enough data yet for some analysis:{' '}
                    {insights.insufficient_data.join(' ')}
                  </p>
                )}
              </>
            )}
          </>
        )}
      </section>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card>
          <CardHeader
            title="XP, streaks & achievements"
            description="Earned only from verified completed learning events."
          />
          {!summary ? (
            <>
              <p className="text-sm leading-relaxed text-muted">
                XP, streak and achievement records are not available yet. They begin only
                after verified learning activity is recorded — nothing is estimated.
              </p>
              <Link
                to="/gamification"
                className="mt-4 inline-flex items-center gap-1.5 text-sm font-medium text-primary hover:underline"
              >
                <Trophy className="h-4 w-4" aria-hidden="true" />
                Open gamification
              </Link>
            </>
          ) : (
            <>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="text-xs font-medium uppercase tracking-wide text-muted">
                    Level {summary.level.level}
                  </p>
                  <p className="mt-0.5 text-base font-semibold text-fg">
                    {summary.level.title}
                  </p>
                  <p className="mt-0.5 text-sm font-semibold text-primary">
                    {summary.total_xp.toLocaleString()} XP
                  </p>
                </div>
                <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
                  <Trophy className="h-5 w-5" aria-hidden="true" />
                </span>
              </div>
              <div
                className="mt-3 h-1.5 overflow-hidden rounded-full bg-surface"
                role="progressbar"
                aria-label="Progress to next level"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={summary.level.progress_percent}
              >
                <div
                  className="h-full rounded-full bg-primary"
                  style={{ width: `${summary.level.progress_percent}%` }}
                />
              </div>
              <p className="mt-1.5 text-xs leading-relaxed text-muted">
                {summary.level.is_max_level
                  ? 'Highest level reached.'
                  : summary.total_xp === 0
                    ? `No XP yet. ${summary.level.xp_to_next_level ?? 0} XP to reach level ${
                        summary.level.level + 1
                      }.`
                    : `${summary.level.xp_to_next_level ?? 0} XP to level ${
                        summary.level.level + 1
                      }.`}
              </p>

              <div className="mt-4 grid grid-cols-3 gap-2.5">
                <div className="rounded-xl border border-border p-3 text-center">
                  <Flame
                    className={`mx-auto h-4 w-4 ${
                      summary.current_streak > 0 ? 'text-warning' : 'text-muted'
                    }`}
                    aria-hidden="true"
                  />
                  <p className="mt-1 text-sm font-semibold text-fg">
                    {summary.current_streak}{' '}
                    {summary.current_streak === 1 ? 'day' : 'days'}
                  </p>
                  <p className="text-[11px] text-muted">Current streak</p>
                </div>
                <div className="rounded-xl border border-border p-3 text-center">
                  <CalendarClock
                    className="mx-auto h-4 w-4 text-primary"
                    aria-hidden="true"
                  />
                  <p className="mt-1 text-sm font-semibold text-fg">
                    {summary.best_streak} {summary.best_streak === 1 ? 'day' : 'days'}
                  </p>
                  <p className="text-[11px] text-muted">Best streak</p>
                </div>
                <div className="rounded-xl border border-border p-3 text-center">
                  <Award
                    className={`mx-auto h-4 w-4 ${
                      summary.badges_earned > 0 ? 'text-success' : 'text-muted'
                    }`}
                    aria-hidden="true"
                  />
                  <p className="mt-1 text-sm font-semibold text-fg">
                    {summary.badges_earned}/{summary.badges_total}
                  </p>
                  <p className="text-[11px] text-muted">Badges</p>
                </div>
              </div>

              {summary.total_xp === 0 &&
                summary.best_streak === 0 &&
                summary.badges_earned === 0 && (
                  <p className="mt-3 text-xs leading-relaxed text-muted">
                    No XP, streak or badge records yet. These begin only after verified
                    learning activities are completed.
                  </p>
                )}
              {summary.last_activity_date && (
                <p className="mt-3 text-xs text-muted">
                  Last verified activity: {formatUtcDate(summary.last_activity_date)} (UTC)
                </p>
              )}

              <div className="mt-4 flex flex-wrap gap-x-4 gap-y-1 text-sm">
                <Link
                  to="/gamification"
                  className="font-medium text-primary hover:underline"
                >
                  View XP & badges
                </Link>
                <Link
                  to="/progress"
                  className="font-medium text-primary hover:underline"
                >
                  My progress
                </Link>
              </div>
            </>
          )}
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

        <Card>
          <CardHeader
            title="Weekly study plan"
            description="A light, evidence-based plan for this UTC week."
          />
          <p className="text-sm leading-relaxed text-muted">
            Generate a focused set of revision, practice and resource tasks from your real
            results, uploaded materials and interests. Suggestions are not guarantees of
            score improvement.
          </p>
          <div className="mt-4 flex flex-col gap-2">
            <Link
              to="/study-plan"
              className="inline-flex items-center gap-1.5 text-sm font-medium text-primary hover:underline"
            >
              <ListChecks className="h-4 w-4" aria-hidden="true" />
              Open study plan
            </Link>
            <Link
              to="/assessments"
              className="inline-flex items-center gap-1.5 text-sm font-medium text-primary hover:underline"
            >
              <ClipboardList className="h-4 w-4" aria-hidden="true" />
              Take an assessment
            </Link>
          </div>
        </Card>
      </div>

      <Card>
        <CardHeader
          title="Recommended resources"
          description="Explained suggestions grounded in your profile and real activity."
        />
        <p className="text-sm leading-relaxed text-muted">
          Book and video recommendations use your selected interests, programme, and real
          resource activity such as searches, views, and saves. Every suggestion shows
          which signals matched — no interests or mastery are guessed.
        </p>
        <div className="mt-4 flex flex-wrap gap-2">
          <Link
            to="/books"
            className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-card px-3.5 py-2 text-sm font-medium text-fg transition-colors hover:bg-surface"
          >
            Discover recommended books
          </Link>
          <Link
            to="/videos"
            className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-card px-3.5 py-2 text-sm font-medium text-fg transition-colors hover:bg-surface"
          >
            Watch recommended videos
          </Link>
        </div>
      </Card>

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
