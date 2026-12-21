import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import {
  Award,
  CheckCircle2,
  ClipboardCheck,
  ClipboardList,
  FileText,
  Gauge,
  Lightbulb,
  ListChecks,
  PlayCircle,
  Sparkles,
  Target,
  TrendingUp,
} from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { Card, CardHeader } from '@/components/common/Card';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { CardSkeleton, PageLoader } from '@/components/common/Spinner';
import { MetricCard } from '@/components/dashboard/MetricCard';
import { AssessmentForm } from '@/components/assessments/AssessmentForm';
import { AttemptHistoryPanel } from '@/components/assessments/AttemptHistoryPanel';
import { useAssessmentDashboard, useAssessments } from '@/hooks/useAssessments';
import { useLearningInsights } from '@/hooks/usePersonalization';
import {
  DIFFICULTY_LABELS,
  SOURCE_TYPE_LABELS,
  TOPIC_STATUS_LABELS,
  TOPIC_STATUS_TONES,
  formatAccuracy,
  formatPercentage,
  learningErrorMessage,
  learningErrorTitle,
} from '@/utils/learning';
import { formatDateTime } from '@/utils/resources';

export function AssessmentsPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const suggestedTopic = (searchParams.get('topic') ?? '').trim();
  const dashboardQuery = useAssessmentDashboard();
  const insightsQuery = useLearningInsights();
  const assessmentsQuery = useAssessments(20, 0);

  if (dashboardQuery.isLoading) {
    return <PageLoader label="Loading your assessments…" />;
  }

  if (dashboardQuery.isError || !dashboardQuery.data) {
    return (
      <ErrorState
        title={learningErrorTitle(
          dashboardQuery.error,
          "We couldn't load your assessments",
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
  const stats = dashboard.stats;
  const insights = insightsQuery.data;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="flex items-start gap-3">
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
            <ClipboardCheck className="h-5 w-5" aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <h1 className="text-lg font-semibold tracking-tight text-fg sm:text-xl">
              Weekly Assessments
            </h1>
            <p className="mt-1 max-w-2xl text-sm leading-relaxed text-muted">
              Generate AI-validated assessments from topics or your uploaded study
              documents, answer one question at a time, and get server-graded results
              with topic-level review.
            </p>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link
            to="/study-plan"
            className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-card px-3.5 py-2 text-sm font-medium text-fg transition-colors hover:bg-surface"
          >
            <Lightbulb className="h-4 w-4" aria-hidden="true" />
            Study plan & insights
          </Link>
          <Link
            to="/gamification"
            className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-card px-3.5 py-2 text-sm font-medium text-fg transition-colors hover:bg-surface"
          >
            <Award className="h-4 w-4" aria-hidden="true" />
            XP & badges
          </Link>
        </div>
      </div>

      <section aria-labelledby="assessment-stats-heading">
        <h2
          id="assessment-stats-heading"
          className="mb-3 text-sm font-semibold uppercase tracking-wide text-muted"
        >
          Your assessment record
        </h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <MetricCard
            label="Available assessments"
            value={String(stats.total_assessments)}
            hint="Assessments generated and stored for your profile."
            icon={<ClipboardList className="h-[18px] w-[18px]" aria-hidden="true" />}
          />
          <MetricCard
            label="Completed attempts"
            value={String(stats.completed_attempts)}
            hint={
              stats.in_progress_attempts > 0
                ? `${stats.in_progress_attempts} in progress · ${stats.total_attempts} total started`
                : `${stats.total_attempts} total attempt${stats.total_attempts === 1 ? '' : 's'} started`
            }
            icon={<CheckCircle2 className="h-[18px] w-[18px]" aria-hidden="true" />}
          />
          <MetricCard
            label="Average score"
            value={formatPercentage(stats.average_percentage, 'Not scored yet')}
            hint={
              stats.average_percentage == null
                ? 'No scored attempts yet. Answers needing review are not counted as a percentage.'
                : 'Average across scored submitted attempts only.'
            }
            icon={<Gauge className="h-[18px] w-[18px]" aria-hidden="true" />}
          />
          <MetricCard
            label="Best score"
            value={formatPercentage(stats.best_percentage, 'Not scored yet')}
            hint={
              stats.total_questions_answered > 0
                ? `${stats.total_correct} of ${stats.total_questions_answered} answered questions correct${
                    stats.needs_review_count > 0
                      ? ` · ${stats.needs_review_count} need review`
                      : ''
                  }`
                : 'Answer and submit an assessment to record real scores.'
            }
            icon={<Award className="h-[18px] w-[18px]" aria-hidden="true" />}
          />
        </div>
        <p className="mt-2 text-xs leading-relaxed text-muted">{dashboard.insights_note}</p>
      </section>

      {dashboard.in_progress_attempts.length > 0 && (
        <Card>
          <CardHeader
            title="Continue where you left off"
            description="These attempts are already started and have not been submitted yet."
          />
          <ul className="space-y-2" aria-label="In-progress attempts">
            {dashboard.in_progress_attempts.map((attempt) => (
              <li
                key={attempt.attempt_id}
                className="flex flex-col gap-2 rounded-xl border border-border p-3.5 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-fg">
                    {attempt.assessment_title}
                  </p>
                  <p className="mt-0.5 text-xs text-muted">
                    Started {formatDateTime(attempt.started_at)} ·{' '}
                    {attempt.question_count}{' '}
                    {attempt.question_count === 1 ? 'question' : 'questions'}
                  </p>
                </div>
                <Link
                  to={`/assessments/${attempt.assessment_id}?attempt=${attempt.attempt_id}`}
                  className="inline-flex shrink-0 items-center gap-1.5 self-start rounded-lg bg-primary px-3 py-1.5 text-xs font-medium text-primary-fg transition-colors hover:bg-primary-hover sm:self-auto"
                  aria-label={`Resume in-progress attempt for ${attempt.assessment_title}`}
                >
                  <PlayCircle className="h-3.5 w-3.5" aria-hidden="true" />
                  Resume
                </Link>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <AssessmentForm
        dashboard={dashboard}
        initialTopic={suggestedTopic || null}
        onGenerated={(assessmentId) => navigate(`/assessments/${assessmentId}`)}
      />

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-1">
          <CardHeader
            title="Recommended topics"
            description="Derived from topics you need to revisit and your selected interests."
          />
          {dashboard.recommended_topics.length > 0 ? (
            <div className="flex flex-wrap gap-2" aria-label="Recommended topics">
              {dashboard.recommended_topics.map((topic) => (
                <Badge key={topic} tone="primary">
                  {topic}
                </Badge>
              ))}
            </div>
          ) : (
            <EmptyState
              compact
              icon={Sparkles}
              title="No recommended topics yet"
              description="Submit an assessment or add interests to your profile and recommendations will be grounded in that real data."
            />
          )}
          <div className="mt-4 flex flex-wrap gap-x-4 gap-y-1 text-sm">
            <Link to="/study-plan" className="font-medium text-primary hover:underline">
              View learning insights
            </Link>
            <Link to="/profile" className="font-medium text-primary hover:underline">
              Manage profile
            </Link>
          </div>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader
            title="Available assessments"
            description="Assessments generated for you. They stay answerable at your own pace."
          />
          {assessmentsQuery.isLoading ? (
            <div className="grid gap-4 sm:grid-cols-2">
              <CardSkeleton />
              <CardSkeleton />
            </div>
          ) : assessmentsQuery.isError && !assessmentsQuery.data ? (
            <ErrorState
              title={learningErrorTitle(
                assessmentsQuery.error,
                "We couldn't load your assessments",
              )}
              message={learningErrorMessage(assessmentsQuery.error)}
              onRetry={() => void assessmentsQuery.refetch()}
            />
          ) : (assessmentsQuery.data?.items.length ?? 0) === 0 ? (
            <EmptyState
              icon={ClipboardList}
              title="No assessments yet"
              description={
                dashboard.can_generate
                  ? 'Use the generator above to create your first assessment from topics or an uploaded study document.'
                  : 'Once AI generation is configured on the server, generated assessments will be listed here.'
              }
            />
          ) : (
            <>
              <ul className="grid gap-4 sm:grid-cols-2" aria-label="Available assessments">
                {assessmentsQuery.data?.items.map((assessment) => (
                  <li
                    key={assessment.id}
                    className="flex h-full flex-col rounded-xl border border-border p-4"
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone="primary">
                        {SOURCE_TYPE_LABELS[assessment.source_type]}
                      </Badge>
                      <Badge tone="neutral">
                        {DIFFICULTY_LABELS[assessment.difficulty]}
                      </Badge>
                      <Badge tone="neutral">
                        {assessment.question_count}{' '}
                        {assessment.question_count === 1 ? 'question' : 'questions'}
                      </Badge>
                    </div>
                    <h3 className="mt-2 break-words text-sm font-semibold text-fg">
                      {assessment.title}
                    </h3>
                    <p className="mt-1 text-xs text-muted">
                      {assessment.topics.length > 0
                        ? `Topics: ${assessment.topics.join(', ')}`
                        : 'General topics'}
                    </p>
                    {assessment.document_filename && (
                      <p className="mt-1 flex items-center gap-1 text-xs text-muted">
                        <FileText className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                        <span className="truncate">{assessment.document_filename}</span>
                      </p>
                    )}
                    {assessment.programme && (
                      <p className="mt-1 text-xs text-muted">
                        Programme: {assessment.programme}
                      </p>
                    )}
                    <p className="mt-1 text-xs text-muted">
                      Created {formatDateTime(assessment.created_at)} · Self-paced
                    </p>
                    <div className="mt-3 flex-1" />
                    <Link
                      to={`/assessments/${assessment.id}`}
                      className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-border bg-card px-3.5 py-2 text-sm font-medium text-fg transition-colors hover:bg-surface"
                      aria-label={`Open assessment ${assessment.title}`}
                    >
                      <ClipboardCheck className="h-4 w-4" aria-hidden="true" />
                      Open assessment
                    </Link>
                  </li>
                ))}
              </ul>
              {(assessmentsQuery.data?.total ?? 0) > (assessmentsQuery.data?.items.length ?? 0) && (
                <p className="mt-3 text-xs text-muted">
                  Showing {assessmentsQuery.data?.items.length} of{' '}
                  {assessmentsQuery.data?.total} assessments.
                </p>
              )}
            </>
          )}
        </Card>
      </div>

      <Card>
        <CardHeader
          title="Topic performance"
          description="Topic-level accuracy is only classified once enough graded answers exist."
        />
        {insightsQuery.isLoading ? (
          <div className="grid gap-4 sm:grid-cols-2" role="status" aria-busy="true">
            <span className="sr-only">Loading topic performance…</span>
            <CardSkeleton />
            <CardSkeleton />
          </div>
        ) : insightsQuery.isError && !insights ? (
          <ErrorState
            title={learningErrorTitle(
              insightsQuery.error,
              "We couldn't load topic performance",
            )}
            message={learningErrorMessage(insightsQuery.error)}
            onRetry={() => void insightsQuery.refetch()}
          />
        ) : !insights || insights.topics.length === 0 ? (
          <EmptyState
            icon={Target}
            title="No topic performance yet"
            description="Topic-level results appear after you submit an assessment with topic metadata. Nothing is estimated before then."
          />
        ) : (
          <>
            <ul className="space-y-4" aria-label="Topic performance">
              {insights.topics.map((topic) => {
                const hasEnoughEvidence = topic.graded >= 3 && topic.accuracy != null;
                return (
                  <li key={topic.topic} className="rounded-xl border border-border p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="text-sm font-semibold text-fg">{topic.topic}</h3>
                        <Badge tone={TOPIC_STATUS_TONES[topic.status]}>
                          {TOPIC_STATUS_LABELS[topic.status]}
                        </Badge>
                      </div>
                      <p className="text-xs text-muted">
                        {topic.correct} correct · {topic.incorrect} incorrect
                        {topic.needs_review > 0 && ` · ${topic.needs_review} needs review`}
                        {topic.unanswered > 0 && ` · ${topic.unanswered} unanswered`}
                      </p>
                    </div>
                    {hasEnoughEvidence ? (
                      <div className="mt-3">
                        <div className="mb-1 flex items-center justify-between text-xs text-muted">
                          <span>Accuracy</span>
                          <span className="font-medium text-fg">
                            {formatAccuracy(topic.accuracy)}
                          </span>
                        </div>
                        <div
                          className="h-2 overflow-hidden rounded-full bg-surface"
                          role="progressbar"
                          aria-label={`${topic.topic} accuracy`}
                          aria-valuenow={Math.round((topic.accuracy ?? 0) * 100)}
                          aria-valuemin={0}
                          aria-valuemax={100}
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
                        {topic.graded} graded {topic.graded === 1 ? 'answer' : 'answers'} so
                        far — not enough to visualise accuracy by topic.
                      </p>
                    )}
                    <p className="mt-2 flex items-start gap-1.5 text-xs leading-relaxed text-muted">
                      <TrendingUp className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                      <span>{topic.evidence_note}</span>
                    </p>
                  </li>
                );
              })}
            </ul>
            <div className="mt-4">
              <Link
                to="/study-plan"
                className="inline-flex items-center gap-1.5 text-sm font-medium text-primary hover:underline"
              >
                <ListChecks className="h-4 w-4" aria-hidden="true" />
                See evidence-based recommendations and your study plan
              </Link>
            </div>
          </>
        )}
      </Card>

      <AttemptHistoryPanel />
    </div>
  );
}
