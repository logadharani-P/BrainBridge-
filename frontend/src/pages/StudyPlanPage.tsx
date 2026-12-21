import { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  ClipboardList,
  Compass,
  FileText,
  Layers,
  ListChecks,
  RefreshCw,
  Sparkles,
  Target,
  TrendingDown,
  TrendingUp,
} from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { Card, CardHeader } from '@/components/common/Card';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { CardSkeleton } from '@/components/common/Spinner';
import { RecommendationCard } from '@/components/learning/RecommendationCard';
import {
  useCompleteStudyPlanItem,
  useGenerateStudyPlan,
  useLearningInsights,
  useStudyPlan,
} from '@/hooks/usePersonalization';
import type {
  PlanPriority,
  StudyPlanItemOut,
  TopicInsightOut,
  TrendLabel,
} from '@/types/api';
import {
  PLAN_ACTIVITY_LABELS,
  PLAN_PRIORITY_LABELS,
  PLAN_PRIORITY_TONES,
  QUESTION_TYPE_LABELS,
  TOPIC_STATUS_LABELS,
  TOPIC_STATUS_TONES,
  TREND_LABELS,
  formatAccuracy,
  formatPercentage,
  formatUtcDate,
  learningErrorMessage,
  learningErrorTitle,
} from '@/utils/learning';
import { formatDateTime } from '@/utils/resources';

function trendTone(trend: TrendLabel): 'success' | 'warning' | 'neutral' {
  if (trend === 'improving') return 'success';
  if (trend === 'declining') return 'warning';
  return 'neutral';
}

function TrendIcon({ trend }: { trend: TrendLabel }) {
  if (trend === 'improving') {
    return <TrendingUp className="h-3.5 w-3.5" aria-hidden="true" />;
  }
  if (trend === 'declining') {
    return <TrendingDown className="h-3.5 w-3.5" aria-hidden="true" />;
  }
  return <Activity className="h-3.5 w-3.5" aria-hidden="true" />;
}

function TopicInsightCard({ topic }: { topic: TopicInsightOut }) {
  const hasEnoughEvidence = topic.graded >= 3 && topic.accuracy != null;
  return (
    <li className="rounded-xl border border-border p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="text-sm font-semibold text-fg">{topic.topic}</h3>
          <Badge tone={TOPIC_STATUS_TONES[topic.status]}>
            {TOPIC_STATUS_LABELS[topic.status]}
          </Badge>
        </div>
        <span className="text-xs text-muted">
          {topic.correct} correct · {topic.incorrect} incorrect
          {topic.needs_review > 0 && ` · ${topic.needs_review} needs review`}
        </span>
      </div>

      {hasEnoughEvidence ? (
        <div className="mt-3">
          <div className="mb-1 flex items-center justify-between text-xs text-muted">
            <span>
              Accuracy across {topic.graded} graded answers
            </span>
            <span className="font-medium text-fg">
              {formatAccuracy(topic.accuracy)}
            </span>
          </div>
          <div
            className="h-2 overflow-hidden rounded-full bg-surface"
            role="progressbar"
            aria-label={`${topic.topic} accuracy`}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round((topic.accuracy ?? 0) * 100)}
          >
            <div
              className={`h-full rounded-full ${
                topic.status === 'strength'
                  ? 'bg-success'
                  : topic.status === 'needs_improvement'
                    ? 'bg-warning'
                    : 'bg-primary'
              }`}
              style={{ width: `${Math.round((topic.accuracy ?? 0) * 100)}%` }}
            />
          </div>
        </div>
      ) : (
        <p className="mt-2 text-xs text-muted">
          {topic.graded} graded {topic.graded === 1 ? 'answer' : 'answers'} so far —
          not enough to visualise accuracy for this topic.
        </p>
      )}

      <p className="mt-2 text-xs leading-relaxed text-muted">{topic.evidence_note}</p>
    </li>
  );
}

function priorityLabel(priority: PlanPriority): string {
  return PLAN_PRIORITY_LABELS[priority];
}

export function StudyPlanPage() {
  const insightsQuery = useLearningInsights();
  const planQuery = useStudyPlan();
  const generatePlan = useGenerateStudyPlan();
  const completeItem = useCompleteStudyPlanItem();

  const [completingId, setCompletingId] = useState<string | null>(null);
  const [completionErrors, setCompletionErrors] = useState<Record<string, string>>(
    {},
  );

  const handleGenerate = async () => {
    try {
      await generatePlan.mutateAsync();
    } catch {
      // Rendered from the mutation error state below.
    }
  };

  const handleComplete = async (item: StudyPlanItemOut) => {
    setCompletingId(item.id);
    setCompletionErrors((previous) => {
      const next = { ...previous };
      delete next[item.id];
      return next;
    });
    try {
      await completeItem.mutateAsync(item.id);
    } catch (error) {
      setCompletionErrors((previous) => ({
        ...previous,
        [item.id]: learningErrorMessage(
          error,
          'This task could not be verified as complete yet.',
        ),
      }));
    } finally {
      setCompletingId(null);
    }
  };

  const insights = insightsQuery.data;
  const planResponse = planQuery.data;
  const plan = planResponse?.plan ?? null;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="flex items-start gap-3">
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
            <Compass className="h-5 w-5" aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <h1 className="text-xl font-semibold tracking-tight text-fg sm:text-2xl">
              Study Plan
            </h1>
            <p className="mt-1 max-w-2xl text-sm leading-relaxed text-muted">
              Personalised insights, evidence-based recommendations and a light weekly
              plan built only from your real assessment results, interests and uploaded
              study materials. Suggestions are not guarantees of score improvement.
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
            to="/gamification"
            className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-card px-3.5 py-2 text-sm font-medium text-fg transition-colors hover:bg-surface"
          >
            <Sparkles className="h-4 w-4" aria-hidden="true" />
            XP & badges
          </Link>
        </div>
      </div>

      <section aria-labelledby="study-plan-heading" className="space-y-4">
        <div>
          <h2
            id="study-plan-heading"
            className="text-base font-semibold tracking-tight text-fg"
          >
            This week&apos;s study plan
          </h2>
          <p className="mt-0.5 text-sm text-muted">
            The plan covers the current UTC week (Monday–Sunday) and stays intentionally
            light. Assessment tasks complete only after matching submitted work is
            verified on the server.
          </p>
        </div>

        <Card>
          {planQuery.isLoading ? (
            <div className="space-y-3" role="status" aria-busy="true">
              <span className="sr-only">Loading your study plan…</span>
              <CardSkeleton />
              <CardSkeleton />
            </div>
          ) : planQuery.isError ? (
            <ErrorState
              title={learningErrorTitle(
                planQuery.error,
                "We couldn't load your study plan",
              )}
              message={learningErrorMessage(planQuery.error)}
              onRetry={() => void planQuery.refetch()}
            />
          ) : planResponse && !plan ? (
            <>
              <div className="mb-4 flex flex-wrap items-center gap-2">
                <Badge tone="neutral">
                  Week of {formatUtcDate(planResponse.week_start)} –{' '}
                  {formatUtcDate(planResponse.week_end)}
                </Badge>
              </div>
              <EmptyState
                icon={ListChecks}
                title="No study plan for this week yet"
                description={planResponse.note}
                action={
                  <Button
                    type="button"
                    onClick={() => void handleGenerate()}
                    loading={generatePlan.isPending}
                    disabled={!planResponse.can_generate || generatePlan.isPending}
                    leftIcon={<Sparkles className="h-4 w-4" aria-hidden="true" />}
                  >
                    {generatePlan.isPending
                      ? 'Generating study plan…'
                      : "Generate this week's plan"}
                  </Button>
                }
              />
            </>
          ) : plan ? (
            <>
              <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone="primary">
                      Week of {formatUtcDate(plan.week_start)} –{' '}
                      {formatUtcDate(plan.week_end)}
                    </Badge>
                    <Badge tone={plan.completed_count > 0 ? 'success' : 'neutral'}>
                      {plan.completed_count} of {plan.total_count} tasks completed
                    </Badge>
                  </div>
                  <p className="mt-2 max-w-2xl text-xs leading-relaxed text-muted">
                    {planResponse?.note}
                  </p>
                </div>
                <span className="shrink-0 text-sm font-semibold text-fg">
                  {plan.completion_percent}% complete
                </span>
              </div>

              <div
                className="mt-3 h-2 overflow-hidden rounded-full bg-surface"
                role="progressbar"
                aria-label="Weekly study plan completion"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={plan.completion_percent}
              >
                <div
                  className="h-full rounded-full bg-primary"
                  style={{ width: `${plan.completion_percent}%` }}
                />
              </div>

              {plan.items.length === 0 ? (
                <div className="mt-4">
                  <EmptyState
                    compact
                    icon={ListChecks}
                    title="This plan has no tasks"
                    description="No suggestions were generated for this week from the available signals."
                  />
                </div>
              ) : (
                <ul className="mt-4 space-y-3" aria-label="Weekly study plan tasks">
                  {plan.items.map((item) => {
                    const completed = item.completed;
                    const suggestionOnly = !item.can_mark_complete;
                    const itemError = completionErrors[item.id];
                    const assessmentTarget = item.topic
                      ? `/assessments?topic=${encodeURIComponent(item.topic)}`
                      : '/assessments';
                    const materialTarget =
                      item.activity_type === 'review'
                        ? '/materials'
                        : item.activity_type === 'resource'
                          ? '/books'
                          : assessmentTarget;
                    return (
                      <li
                        key={item.id}
                        className={`rounded-xl border p-4 ${
                          completed
                            ? 'border-success/40 bg-success/5'
                            : 'border-border'
                        }`}
                      >
                        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-2">
                              <Badge tone={completed ? 'success' : 'neutral'}>
                                {completed ? 'Completed' : 'Open'}
                              </Badge>
                              <Badge tone="neutral">
                                {PLAN_ACTIVITY_LABELS[item.activity_type]}
                              </Badge>
                              <Badge tone={PLAN_PRIORITY_TONES[item.priority]}>
                                {priorityLabel(item.priority)}
                              </Badge>
                              {item.topic && (
                                <Badge tone="primary">{item.topic}</Badge>
                              )}
                              {suggestionOnly && (
                                <Badge tone="warning">Suggestion only</Badge>
                              )}
                            </div>
                            <h3 className="mt-2 break-words text-sm font-semibold text-fg">
                              {item.title}
                            </h3>
                            <p className="mt-1 text-xs leading-relaxed text-muted">
                              {item.reason}
                            </p>
                            {item.target_label && (
                              <p className="mt-1 text-xs text-muted">
                                Target: {item.target_label}
                              </p>
                            )}
                            {completed && item.completed_at && (
                              <p className="mt-2 flex items-center gap-1.5 text-xs font-medium text-success">
                                <CheckCircle2
                                  className="h-3.5 w-3.5"
                                  aria-hidden="true"
                                />
                                Verified and completed{' '}
                                {formatDateTime(item.completed_at)}
                              </p>
                            )}
                          </div>

                          <div className="flex shrink-0 flex-col items-start gap-2 sm:items-end">
                            {!completed && !suggestionOnly && (
                              <>
                                <Button
                                  type="button"
                                  variant="secondary"
                                  size="sm"
                                  loading={completingId === item.id}
                                  onClick={() => void handleComplete(item)}
                                  leftIcon={
                                    <CheckCircle2
                                      className="h-4 w-4"
                                      aria-hidden="true"
                                    />
                                  }
                                >
                                  {completingId === item.id
                                    ? 'Verifying…'
                                    : 'Verify & mark complete'}
                                </Button>
                                <Link
                                  to={assessmentTarget}
                                  className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
                                  aria-label={`Open matching assessment for ${item.title}`}
                                >
                                  <ClipboardCheck
                                    className="h-3.5 w-3.5"
                                    aria-hidden="true"
                                  />
                                  Open matching assessment
                                </Link>
                              </>
                            )}
                            {!completed && suggestionOnly && (
                              <Link
                                to={materialTarget}
                                className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-1.5 text-xs font-medium text-fg transition-colors hover:bg-surface"
                              >
                                {item.activity_type === 'resource' ? (
                                  <Layers
                                    className="h-3.5 w-3.5"
                                    aria-hidden="true"
                                  />
                                ) : (
                                  <FileText
                                    className="h-3.5 w-3.5"
                                    aria-hidden="true"
                                  />
                                )}
                                {item.activity_type === 'resource'
                                  ? 'Explore resources'
                                  : 'Open study materials'}
                              </Link>
                            )}
                          </div>
                        </div>

                        {suggestionOnly && !completed && (
                          <p className="mt-3 text-xs leading-relaxed text-muted">
                            This task is a suggestion only and has no verified completion
                            event, so it cannot be marked complete from the client.
                          </p>
                        )}

                        {itemError && (
                          <div className="mt-3">
                            <ErrorState
                              title="Verified activity required"
                              message={itemError}
                            />
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
            </>
          ) : null}

          {generatePlan.isError && (
            <div className="mt-4">
              <ErrorState
                title={learningErrorTitle(
                  generatePlan.error,
                  "We couldn't generate your study plan",
                )}
                message={learningErrorMessage(generatePlan.error)}
              />
            </div>
          )}

          {plan && (
            <div className="mt-4 border-t border-border pt-3">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                loading={planQuery.isFetching}
                onClick={() => void planQuery.refetch()}
                leftIcon={<RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />}
              >
                Check for verified completions
              </Button>
              <p className="mt-1.5 text-xs text-muted">
                Supported assessment tasks are also auto-checked when this plan loads.
              </p>
            </div>
          )}
        </Card>
      </section>

      <section aria-labelledby="insights-heading" className="space-y-4">
        <div>
          <h2
            id="insights-heading"
            className="text-base font-semibold tracking-tight text-fg"
          >
            Learning insights
          </h2>
          <p className="mt-0.5 text-sm text-muted">
            Derived from your submitted assessment answers. A single low score is not
            treated as a permanent weakness, and topics need enough graded answers before
            they are classified.
          </p>
        </div>

        {insightsQuery.isLoading ? (
          <div className="grid gap-4 sm:grid-cols-2" role="status" aria-busy="true">
            <span className="sr-only">Loading learning insights…</span>
            <CardSkeleton />
            <CardSkeleton />
          </div>
        ) : insightsQuery.isError || !insights ? (
          <ErrorState
            title={learningErrorTitle(
              insightsQuery.error,
              "We couldn't load your learning insights",
            )}
            message={learningErrorMessage(insightsQuery.error)}
            onRetry={() => void insightsQuery.refetch()}
          />
        ) : !insights.has_assessment_data ? (
          <Card>
            <EmptyState
              icon={TrendingUp}
              title="No assessment insights yet"
              description="Topic strengths, topics to revisit, repeated mistakes and trend analysis appear after you submit a real assessment. Nothing is inferred from page visits or resources alone."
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
        ) : (
          <>
            <Card>
              <CardHeader
                title="Overall assessment performance"
                description="Scores are averages across submitted attempts with a real graded percentage. Answers needing review are excluded from accuracy."
              />
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <div className="rounded-xl border border-border p-4">
                  <p className="text-xs font-medium uppercase tracking-wide text-muted">
                    Average score
                  </p>
                  <p className="mt-1 text-2xl font-semibold text-fg">
                    {formatPercentage(
                      insights.overall.average_percentage,
                      'Not scored yet',
                    )}
                  </p>
                  <p className="mt-1 text-xs text-muted">
                    {insights.overall.completed_attempts} completed{' '}
                    {insights.overall.completed_attempts === 1
                      ? 'attempt'
                      : 'attempts'}
                  </p>
                </div>
                <div className="rounded-xl border border-border p-4">
                  <p className="text-xs font-medium uppercase tracking-wide text-muted">
                    Best score
                  </p>
                  <p className="mt-1 text-2xl font-semibold text-fg">
                    {formatPercentage(
                      insights.overall.best_percentage,
                      'Not scored yet',
                    )}
                  </p>
                  <p className="mt-1 text-xs text-muted">
                    {insights.overall.total_answered} answered questions
                  </p>
                </div>
                <div className="rounded-xl border border-border p-4">
                  <p className="text-xs font-medium uppercase tracking-wide text-muted">
                    Latest score
                  </p>
                  <p className="mt-1 text-2xl font-semibold text-fg">
                    {formatPercentage(
                      insights.overall.latest_percentage,
                      'Not scored yet',
                    )}
                  </p>
                  <div className="mt-1.5 flex flex-wrap items-center gap-2">
                    <Badge tone={trendTone(insights.overall.trend)}>
                      <TrendIcon trend={insights.overall.trend} />
                      <span className="ml-1">
                        {TREND_LABELS[insights.overall.trend]}
                      </span>
                    </Badge>
                    {insights.overall.trend_delta_points != null && (
                      <span className="text-xs text-muted">
                        {insights.overall.trend_delta_points > 0 ? '+' : ''}
                        {Math.round(insights.overall.trend_delta_points * 100) / 100}{' '}
                        points vs previous attempt
                      </span>
                    )}
                  </div>
                </div>
                <div className="rounded-xl border border-border p-4">
                  <p className="text-xs font-medium uppercase tracking-wide text-muted">
                    Answer accuracy
                  </p>
                  <p className="mt-1 text-2xl font-semibold text-fg">
                    {formatAccuracy(
                      insights.overall.accuracy,
                      'Not enough graded answers',
                    )}
                  </p>
                  <p className="mt-1 text-xs text-muted">
                    {insights.overall.total_correct} correct ·{' '}
                    {insights.overall.total_incorrect} incorrect
                    {insights.overall.total_needs_review > 0 &&
                      ` · ${insights.overall.total_needs_review} needs review`}
                  </p>
                </div>
              </div>

              {insights.overall.in_progress_attempts > 0 && (
                <p className="mt-3 flex items-start gap-1.5 text-xs leading-relaxed text-muted">
                  <AlertTriangle
                    className="mt-0.5 h-3.5 w-3.5 shrink-0"
                    aria-hidden="true"
                  />
                  <span>
                    {insights.overall.in_progress_attempts} attempt
                    {insights.overall.in_progress_attempts === 1 ? ' is' : 's are'} in
                    progress and not counted in scores until submitted.
                  </span>
                </p>
              )}

              {insights.insufficient_data.length > 0 && (
                <div className="mt-3 rounded-xl border border-border bg-surface/60 p-3">
                  <p className="text-xs font-medium text-fg">
                    Where there isn&apos;t enough data yet
                  </p>
                  <ul className="mt-1 list-disc space-y-0.5 pl-5 text-xs leading-relaxed text-muted">
                    {insights.insufficient_data.map((note) => (
                      <li key={note}>{note}</li>
                    ))}
                  </ul>
                </div>
              )}
            </Card>

            <div className="grid gap-4 lg:grid-cols-2">
              <Card>
                <CardHeader
                  title="Strongest topics"
                  description="Topics with at least 3 graded answers and 75% or higher accuracy."
                />
                {insights.strengths.length === 0 ? (
                  <EmptyState
                    compact
                    icon={Target}
                    title="No topic strengths identified yet"
                    description="A topic becomes a strength after enough graded answers show consistently strong accuracy."
                  />
                ) : (
                  <ul className="space-y-3" aria-label="Strongest topics">
                    {insights.strengths.map((topic) => (
                      <TopicInsightCard key={topic.topic} topic={topic} />
                    ))}
                  </ul>
                )}
              </Card>

              <Card>
                <CardHeader
                  title="Topics to revisit"
                  description="Lower accuracy with multiple incorrect answers across more than one assessment — not a judgement from a single low score."
                />
                {insights.focus_topics.length === 0 ? (
                  <EmptyState
                    compact
                    icon={Target}
                    title="No topics flagged for improvement"
                    description={
                      insights.insufficient_data.length > 0
                        ? 'Either no topic has enough graded evidence yet or no topic meets the revisit threshold.'
                        : 'No topic currently meets the threshold for focused revision.'
                    }
                  />
                ) : (
                  <ul className="space-y-3" aria-label="Topics to revisit">
                    {insights.focus_topics.map((topic) => (
                      <TopicInsightCard key={topic.topic} topic={topic} />
                    ))}
                  </ul>
                )}
              </Card>
            </div>

            <div className="grid gap-4 lg:grid-cols-2">
              <Card>
                <CardHeader
                  title="Repeated mistakes"
                  description="The same topic missed at least twice across multiple assessments with low accuracy."
                />
                {insights.repeated_mistakes.length === 0 ? (
                  <EmptyState
                    compact
                    icon={Layers}
                    title="No repeated mistakes detected"
                    description="This list appears only when the same topic is missed across more than one submitted assessment."
                  />
                ) : (
                  <ul className="space-y-3" aria-label="Repeated mistakes">
                    {insights.repeated_mistakes.map((mistake) => (
                      <li
                        key={mistake.topic}
                        className="rounded-xl border border-border p-4"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <h3 className="text-sm font-semibold text-fg">
                            {mistake.topic}
                          </h3>
                          <Badge tone="warning">
                            {mistake.incorrect_count} incorrect across{' '}
                            {mistake.assessments_count} assessments
                          </Badge>
                        </div>
                        <p className="mt-1.5 text-xs leading-relaxed text-muted">
                          Accuracy:{' '}
                          {formatAccuracy(
                            mistake.accuracy,
                            'Not enough graded answers',
                          )}
                          {mistake.question_types.length > 0 &&
                            ` · Question types: ${mistake.question_types
                              .map(
                                (type) =>
                                  QUESTION_TYPE_LABELS[
                                    type as keyof typeof QUESTION_TYPE_LABELS
                                  ] ?? type,
                              )
                              .join(', ')}`}
                          {' · '}Last missed {formatDateTime(mistake.last_missed_at)}
                        </p>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>

              <Card>
                <CardHeader
                  title="Question types to practise"
                  description="Question types with enough graded answers and accuracy below 75%."
                />
                {insights.weak_question_types.length === 0 ? (
                  <EmptyState
                    compact
                    icon={ClipboardCheck}
                    title="No weak question types identified"
                    description="Question-type analysis appears after at least 3 graded answers of a type."
                  />
                ) : (
                  <ul className="space-y-3" aria-label="Question types to practise">
                    {insights.weak_question_types.map((item) => (
                      <li
                        key={item.question_type}
                        className="rounded-xl border border-border p-4"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <h3 className="text-sm font-semibold text-fg">
                            {QUESTION_TYPE_LABELS[
                              item.question_type as keyof typeof QUESTION_TYPE_LABELS
                            ] ?? item.question_type}
                          </h3>
                          <Badge
                            tone={
                              item.status === 'needs_improvement'
                                ? 'warning'
                                : 'neutral'
                            }
                          >
                            {item.status === 'needs_improvement'
                              ? 'Needs improvement'
                              : 'Developing'}
                          </Badge>
                        </div>
                        <p className="mt-1.5 text-xs leading-relaxed text-muted">
                          {formatAccuracy(item.accuracy, 'Not enough graded answers')}{' '}
                          accuracy · {item.correct} correct, {item.incorrect} incorrect
                          {item.needs_review > 0 &&
                            ` · ${item.needs_review} needs review`}
                        </p>
                        <p className="mt-1 text-xs leading-relaxed text-muted">
                          {item.evidence_note}
                        </p>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            </div>

            {insights.trend_points.length > 0 && (
              <Card>
                <CardHeader
                  title="Recent score trend"
                  description="Submitted attempts with a scored percentage. Answers needing review are shown but excluded from percentage comparisons."
                />
                <ol className="space-y-2" aria-label="Recent score trend">
                  {insights.trend_points.map((point) => (
                    <li
                      key={point.attempt_id}
                      className="flex flex-col gap-1 rounded-xl border border-border p-3 sm:flex-row sm:items-center sm:justify-between"
                    >
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium text-fg">
                          {point.assessment_title}
                        </p>
                        <p className="mt-0.5 text-xs text-muted">
                          Submitted {formatDateTime(point.submitted_at)}
                        </p>
                      </div>
                      <div className="flex shrink-0 items-center gap-3">
                        <span className="text-sm font-semibold text-fg">
                          {formatPercentage(point.percentage, 'Pending review')}
                        </span>
                        <Link
                          to={`/assessments/${point.assessment_id}/results/${point.attempt_id}`}
                          className="text-xs font-medium text-primary hover:underline"
                          aria-label={`View results for ${point.assessment_title}`}
                        >
                          View results
                        </Link>
                      </div>
                    </li>
                  ))}
                </ol>
              </Card>
            )}
          </>
        )}
      </section>

      {insightsQuery.isLoading ? null : insightsQuery.isError || !insights ? null : (
        <section aria-labelledby="recommendations-heading" className="space-y-4">
          <div>
            <h2
              id="recommendations-heading"
              className="text-base font-semibold tracking-tight text-fg"
            >
              Recommended next steps
            </h2>
            <p className="mt-0.5 text-sm text-muted">
              Each suggestion shows what to do, why it is suggested, the real signals
              behind it, and a direct action.
            </p>
          </div>
          {insights.recommendations.length === 0 ? (
            <Card>
              <EmptyState
                compact
                icon={Sparkles}
                title="No recommendations yet"
                description="Suggestions appear once there is real assessment activity or at least one saved learning interest."
              />
            </Card>
          ) : (
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {insights.recommendations.map((recommendation) => (
                <RecommendationCard
                  key={recommendation.id}
                  recommendation={recommendation}
                />
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
