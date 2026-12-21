import { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  Award,
  CalendarCheck,
  ClipboardList,
  Flame,
  History,
  ListChecks,
  Sparkles,
  Target,
  TrendingUp,
  Trophy,
} from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { Card, CardHeader } from '@/components/common/Card';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { CardSkeleton, PageLoader } from '@/components/common/Spinner';
import { AchievementCard } from '@/components/gamification/AchievementCard';
import {
  useGamificationDashboard,
  useLearningActivityHistory,
  useXpHistory,
} from '@/hooks/useGamification';
import {
  eventTypeLabel,
  formatAccuracy,
  formatUtcDate,
  formatXp,
  learningErrorMessage,
  learningErrorTitle,
} from '@/utils/learning';
import { formatDateTime } from '@/utils/resources';

const PAGE_SIZE = 10;

interface PaginationProps {
  offset: number;
  limit: number;
  total: number;
  onChange: (offset: number) => void;
  label: string;
}

function Pagination({ offset, limit, total, onChange, label }: PaginationProps) {
  if (total === 0) return null;
  const start = offset + 1;
  const end = Math.min(offset + limit, total);
  const hasPrevious = offset > 0;
  const hasNext = offset + limit < total;
  return (
    <nav
      aria-label={label}
      className="mt-4 flex flex-wrap items-center justify-between gap-3"
    >
      <p className="text-xs text-muted" aria-live="polite">
        Showing {start}–{end} of {total}
      </p>
      {(hasPrevious || hasNext) && (
        <div className="flex items-center gap-2">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={!hasPrevious}
            onClick={() => onChange(Math.max(0, offset - limit))}
          >
            Previous
          </Button>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={!hasNext}
            onClick={() => onChange(offset + limit)}
          >
            Next
          </Button>
        </div>
      )}
    </nav>
  );
}

export function GamificationPage() {
  const dashboardQuery = useGamificationDashboard();
  const [xpOffset, setXpOffset] = useState(0);
  const [activityOffset, setActivityOffset] = useState(0);
  const xpQuery = useXpHistory(PAGE_SIZE, xpOffset);
  const activityQuery = useLearningActivityHistory(PAGE_SIZE, activityOffset);

  if (dashboardQuery.isLoading) {
    return <PageLoader label="Loading your XP, streaks and badges…" />;
  }

  if (dashboardQuery.isError || !dashboardQuery.data) {
    return (
      <ErrorState
        title={learningErrorTitle(
          dashboardQuery.error,
          "We couldn't load your gamification record",
        )}
        message={learningErrorMessage(
          dashboardQuery.error,
          'The BrainBridge API did not respond. Check that the backend is running.',
        )}
        onRetry={() => void dashboardQuery.refetch()}
      />
    );
  }

  const dashboard = dashboardQuery.data;
  const { summary, stats } = dashboard;
  const level = summary.level;
  const earned = dashboard.achievements
    .filter((achievement) => achievement.earned)
    .sort((a, b) => (b.unlocked_at ?? '').localeCompare(a.unlocked_at ?? ''));
  const locked = dashboard.achievements.filter((achievement) => !achievement.earned);
  const badgePercent =
    summary.badges_total > 0
      ? Math.round((summary.badges_earned / summary.badges_total) * 100)
      : 0;
  const hasNoVerifiedActivity =
    summary.total_xp === 0 &&
    stats.assessments_completed === 0 &&
    summary.best_streak === 0 &&
    summary.badges_earned === 0;

  const xpItems = xpQuery.data?.items ?? [];
  const xpTotal = xpQuery.data?.total ?? 0;
  const activityItems = activityQuery.data?.items ?? [];
  const activityTotal = activityQuery.data?.total ?? 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="flex items-start gap-3">
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
            <Trophy className="h-5 w-5" aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <h1 className="text-xl font-semibold tracking-tight text-fg sm:text-2xl">
              Gamified Learning
            </h1>
            <p className="mt-1 max-w-2xl text-sm leading-relaxed text-muted">
              XP, levels, streaks and badges earned only from verified learning
              activity. Everything here is calculated on the server from your real
              records — nothing is estimated or editable from this page.
            </p>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link
            to="/assessments"
            className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-card px-3.5 py-2 text-sm font-medium text-fg transition-colors hover:bg-surface"
          >
            <ClipboardList className="h-4 w-4" aria-hidden="true" />
            Assessments
          </Link>
          <Link
            to="/study-plan"
            className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-card px-3.5 py-2 text-sm font-medium text-fg transition-colors hover:bg-surface"
          >
            <ListChecks className="h-4 w-4" aria-hidden="true" />
            Study plan
          </Link>
        </div>
      </div>

      {hasNoVerifiedActivity && (
        <Card>
          <EmptyState
            icon={Sparkles}
            title="No verified learning activity yet"
            description="You have 0 XP, no active streak, and no earned badges so far. XP, streaks and achievements begin after you submit a real assessment on the server."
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

      <section aria-labelledby="gamification-summary-heading">
        <h2
          id="gamification-summary-heading"
          className="mb-3 text-sm font-semibold uppercase tracking-wide text-muted"
        >
          Your level, streaks and badges
        </h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="surface-card p-5">
            <div className="flex items-start justify-between gap-3">
              <p className="text-sm font-medium text-muted">Total XP</p>
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
                <Award className="h-[18px] w-[18px]" aria-hidden="true" />
              </span>
            </div>
            <p className="mt-2 text-2xl font-semibold tracking-tight text-fg">
              {summary.total_xp.toLocaleString()} XP
            </p>
            <p className="mt-0.5 text-xs font-medium text-primary">
              Level {level.level}: {level.title}
            </p>
            <div
              className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-surface"
              role="progressbar"
              aria-label="Progress to next level"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={level.progress_percent}
              aria-valuetext={
                level.is_max_level
                  ? 'Maximum level reached'
                  : `${level.progress_percent}% toward level ${level.level + 1}`
              }
            >
              <div
                className="h-full rounded-full bg-primary"
                style={{ width: `${level.progress_percent}%` }}
              />
            </div>
            <p className="mt-2 text-xs leading-relaxed text-muted">
              {level.is_max_level
                ? 'You have reached the highest level.'
                : `${level.current_level_xp} XP earned in this level · ${
                    level.xp_to_next_level ?? 0
                  } XP to level ${level.level + 1}`}
            </p>
            {summary.total_xp === 0 && (
              <p className="mt-1 text-xs leading-relaxed text-muted">
                No XP yet. Submit an assessment to start earning XP.
              </p>
            )}
          </div>

          <div className="surface-card p-5">
            <div className="flex items-start justify-between gap-3">
              <p className="text-sm font-medium text-muted">Current streak</p>
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-warning/10 text-warning">
                <Flame className="h-[18px] w-[18px]" aria-hidden="true" />
              </span>
            </div>
            <p className="mt-2 text-2xl font-semibold tracking-tight text-fg">
              {summary.current_streak}{' '}
              {summary.current_streak === 1 ? 'day' : 'days'}
            </p>
            <div className="mt-1.5 flex flex-wrap items-center gap-2">
              <span className="text-xs text-muted">
                Best streak: {summary.best_streak}{' '}
                {summary.best_streak === 1 ? 'day' : 'days'}
              </span>
              {summary.active_today && <Badge tone="success">Active today</Badge>}
            </div>
            <p className="mt-2 text-xs leading-relaxed text-muted">
              {summary.current_streak === 0
                ? 'No active streak yet. Consecutive UTC days with verified activity build a streak.'
                : summary.last_activity_date
                  ? `Last verified activity: ${formatUtcDate(summary.last_activity_date)} (UTC).`
                  : 'Consecutive UTC days with verified activity build a streak.'}
            </p>
          </div>

          <div className="surface-card p-5">
            <div className="flex items-start justify-between gap-3">
              <p className="text-sm font-medium text-muted">Badges earned</p>
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-success/10 text-success">
                <Trophy className="h-[18px] w-[18px]" aria-hidden="true" />
              </span>
            </div>
            <p className="mt-2 text-2xl font-semibold tracking-tight text-fg">
              {summary.badges_earned} / {summary.badges_total}
            </p>
            <div
              className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-surface"
              role="progressbar"
              aria-label="Badges earned"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={badgePercent}
            >
              <div
                className="h-full rounded-full bg-success"
                style={{ width: `${badgePercent}%` }}
              />
            </div>
            <p className="mt-2 text-xs leading-relaxed text-muted">
              {summary.badges_earned === 0
                ? 'No badges earned yet. Each badge unlocks only when its verified condition is met.'
                : `${badgePercent}% of the achievement catalogue unlocked.`}
            </p>
          </div>

          <div className="surface-card p-5">
            <div className="flex items-start justify-between gap-3">
              <p className="text-sm font-medium text-muted">Learning accuracy</p>
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
                <TrendingUp className="h-[18px] w-[18px]" aria-hidden="true" />
              </span>
            </div>
            <p className="mt-2 text-2xl font-semibold tracking-tight text-fg">
              {stats.assessments_completed === 0
                ? 'No attempts yet'
                : formatAccuracy(stats.accuracy, 'Not enough graded answers')}
            </p>
            <p className="mt-1 text-xs text-muted">
              {stats.assessments_completed}{' '}
              {stats.assessments_completed === 1 ? 'assessment' : 'assessments'}{' '}
              completed
            </p>
            <p className="mt-2 text-xs leading-relaxed text-muted">
              {stats.total_answered > 0
                ? `${stats.total_correct} of ${stats.total_answered} answered questions graded correct.`
                : 'No answered questions recorded yet.'}
            </p>
          </div>
        </div>
        <p className="mt-2 text-xs leading-relaxed text-muted">{dashboard.streak_note}</p>
      </section>

      <section aria-labelledby="achievements-heading" className="space-y-4">
        <div>
          <h2
            id="achievements-heading"
            className="text-base font-semibold tracking-tight text-fg"
          >
            Achievements
          </h2>
          <p className="mt-0.5 text-sm text-muted">
            Earned badges are confirmed on the server; locked badges show real progress
            toward their condition.
          </p>
        </div>

        <Card>
          <CardHeader
            title={`Earned badges (${earned.length})`}
            description="Unlocked by verified learning events, with the timestamp when each condition was met."
          />
          {earned.length === 0 ? (
            <EmptyState
              compact
              icon={Award}
              title="No badges earned yet"
              description="Complete your first submitted assessment to unlock your first achievement."
            />
          ) : (
            <ul
              className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4"
              aria-label="Earned badges"
            >
              {earned.map((achievement) => (
                <li key={achievement.id}>
                  <AchievementCard achievement={achievement} />
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card>
          <CardHeader
            title={`Locked badges (${locked.length})`}
            description="These remain locked until their real conditions are satisfied."
          />
          {locked.length === 0 ? (
            <p className="text-sm leading-relaxed text-muted">
              All badges in the catalogue have been earned.
            </p>
          ) : (
            <ul
              className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4"
              aria-label="Locked badges"
            >
              {locked.map((achievement) => (
                <li key={achievement.id}>
                  <AchievementCard achievement={achievement} />
                </li>
              ))}
            </ul>
          )}
        </Card>
      </section>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card>
          <CardHeader
            title="How XP is earned"
            description="Central server-side rules; client input can never change XP."
          />
          <ul className="space-y-2.5" aria-label="XP rules">
            {dashboard.xp_rules.map((rule) => (
              <li
                key={rule.event_type}
                className="flex items-start justify-between gap-3 rounded-xl border border-border p-3"
              >
                <span className="text-sm leading-relaxed text-fg">{rule.label}</span>
                <span className="shrink-0 text-sm font-semibold text-primary">
                  +{rule.amount} XP
                </span>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-xs leading-relaxed text-muted">
            Each reward is written once to an append-only XP ledger with a unique
            idempotency key per event. Resubmitting the same attempt cannot award XP twice.
          </p>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader
            title="XP ledger history"
            description="Auditable record of every XP award. Entries are added only after a verified event succeeds."
          />
          {xpQuery.isLoading ? (
            <div className="space-y-3" role="status" aria-busy="true">
              <span className="sr-only">Loading XP history…</span>
              <CardSkeleton />
              <CardSkeleton />
            </div>
          ) : xpQuery.isError && xpItems.length === 0 ? (
            <ErrorState
              title={learningErrorTitle(
                xpQuery.error,
                "We couldn't load your XP history",
              )}
              message={learningErrorMessage(xpQuery.error)}
              onRetry={() => void xpQuery.refetch()}
            />
          ) : xpItems.length === 0 ? (
            <EmptyState
              compact
              icon={History}
              title="No XP entries yet"
              description="When you submit an assessment and it is graded on the server, each XP award is recorded here."
            />
          ) : (
            <>
              {xpQuery.isError && (
                <div className="mb-3">
                  <ErrorState
                    title={learningErrorTitle(
                      xpQuery.error,
                      "We couldn't refresh your XP history",
                    )}
                    message={learningErrorMessage(xpQuery.error)}
                    onRetry={() => void xpQuery.refetch()}
                  />
                </div>
              )}
              <ul className="space-y-2.5" aria-label="XP transactions">
                {xpItems.map((entry) => (
                  <li
                    key={entry.id}
                    className="flex flex-col gap-2 rounded-xl border border-border p-3.5 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="min-w-0">
                      <p className="text-sm font-medium text-fg">{entry.description}</p>
                      <p className="mt-0.5 text-xs text-muted">
                        {eventTypeLabel(entry.event_type)} ·{' '}
                        {formatDateTime(entry.created_at)}
                      </p>
                    </div>
                    <span className="shrink-0 text-sm font-semibold text-primary">
                      {formatXp(entry.amount)}
                    </span>
                  </li>
                ))}
              </ul>
              <Pagination
                offset={xpOffset}
                limit={PAGE_SIZE}
                total={xpTotal}
                onChange={setXpOffset}
                label="XP ledger pagination"
              />
            </>
          )}
        </Card>
      </div>

      <Card>
        <CardHeader
          title="Verified learning activity"
          description="Days on which a qualifying learning event was completed. Multiple events on the same UTC day count once toward streaks."
        />
        {activityQuery.isLoading ? (
          <div className="space-y-3" role="status" aria-busy="true">
            <span className="sr-only">Loading learning activity…</span>
            <CardSkeleton />
            <CardSkeleton />
          </div>
        ) : activityQuery.isError && activityItems.length === 0 ? (
          <ErrorState
            title={learningErrorTitle(
              activityQuery.error,
              "We couldn't load your learning activity",
            )}
            message={learningErrorMessage(activityQuery.error)}
            onRetry={() => void activityQuery.refetch()}
          />
        ) : activityItems.length === 0 ? (
          <EmptyState
            icon={Activity}
            title="No verified learning activity yet"
            description="Simply opening a page does not count. A verified assessment submission is recorded here and determines your streak days."
          />
        ) : (
          <>
            {activityQuery.isError && (
              <div className="mb-3">
                <ErrorState
                  title={learningErrorTitle(
                    activityQuery.error,
                    "We couldn't refresh your learning activity",
                  )}
                  message={learningErrorMessage(activityQuery.error)}
                  onRetry={() => void activityQuery.refetch()}
                />
              </div>
            )}
            <ul className="space-y-2.5" aria-label="Learning activity history">
              {activityItems.map((entry) => (
                <li
                  key={entry.id}
                  className="flex flex-col gap-1.5 rounded-xl border border-border p-3.5 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-fg">{entry.description}</p>
                    <p className="mt-0.5 text-xs text-muted">
                      {eventTypeLabel(entry.activity_type)} · Activity day{' '}
                      {formatUtcDate(entry.activity_date)} (UTC) · Recorded{' '}
                      {formatDateTime(entry.occurred_at)}
                    </p>
                  </div>
                  <Badge tone="success">
                    <CalendarCheck className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
                    Verified
                  </Badge>
                </li>
              ))}
            </ul>
            <Pagination
              offset={activityOffset}
              limit={PAGE_SIZE}
              total={activityTotal}
              onChange={setActivityOffset}
              label="Learning activity pagination"
            />
          </>
        )}
        <div className="mt-4 flex flex-wrap gap-x-4 gap-y-1 text-sm">
          <Link
            to="/study-plan"
            className="inline-flex items-center gap-1.5 font-medium text-primary hover:underline"
          >
            <Target className="h-4 w-4" aria-hidden="true" />
            See your personalised study plan
          </Link>
          <Link
            to="/assessments"
            className="font-medium text-primary hover:underline"
          >
            Start a verified assessment
          </Link>
        </div>
      </Card>
    </div>
  );
}
