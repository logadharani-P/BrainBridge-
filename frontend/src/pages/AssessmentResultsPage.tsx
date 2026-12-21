import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  ArrowLeft,
  Award,
  CheckCircle2,
  Clock,
  FileText,
  HelpCircle,
  RefreshCw,
  Sparkles,
  Target,
  XCircle,
} from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { Card, CardHeader } from '@/components/common/Card';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { Spinner, PageLoader } from '@/components/common/Spinner';
import { useAttemptResults, useExplainMistake } from '@/hooks/useAssessments';
import type {
  AttemptAnswerReviewOut,
  MistakeExplanationResponse,
  SourceReferenceOut,
} from '@/types/api';
import {
  GRADING_METHOD_LABELS,
  GRADING_STATUS_LABELS,
  GRADING_STATUS_TONES,
  QUESTION_TYPE_LABELS,
  SOURCE_TYPE_LABELS,
  formatAccuracy,
  formatAnswer,
  formatCompletionTime,
  formatPercentage,
  learningErrorMessage,
  learningErrorTitle,
} from '@/utils/learning';
import { formatDateTime } from '@/utils/resources';

function SourceReference({
  reference,
  showExcerpt = false,
}: {
  reference: SourceReferenceOut;
  showExcerpt?: boolean;
}) {
  return (
    <div className="rounded-xl border border-border bg-surface/60 p-3 text-xs text-muted">
      <p className="flex items-start gap-1.5">
        <FileText className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span>
          <span className="font-medium text-fg">Source: {reference.label}</span>
          {reference.filename ? ` · ${reference.filename}` : ''}
        </span>
      </p>
      {showExcerpt && reference.excerpt && (
        <blockquote className="mt-2 border-l-2 border-primary/40 pl-2.5 leading-relaxed">
          “{reference.excerpt}”
        </blockquote>
      )}
    </div>
  );
}

function AnswerReviewCard({
  answer,
  explanation,
  explanationError,
  explaining,
  onExplain,
}: {
  answer: AttemptAnswerReviewOut;
  explanation: MistakeExplanationResponse | undefined;
  explanationError: string | undefined;
  explaining: boolean;
  onExplain: () => void;
}) {
  return (
    <article
      className="rounded-xl border border-border p-4 sm:p-5"
      aria-label={`Question ${answer.position} review`}
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm font-semibold text-fg">
            Question {answer.position}
          </span>
          <Badge tone="neutral">{QUESTION_TYPE_LABELS[answer.question_type]}</Badge>
          {answer.topic && <Badge tone="neutral">{answer.topic}</Badge>}
          <Badge tone={GRADING_STATUS_TONES[answer.grading_status]}>
            {GRADING_STATUS_LABELS[answer.grading_status]}
          </Badge>
        </div>
        <span className="text-xs font-medium text-muted">
          {answer.awarded_points} / {answer.points}{' '}
          {answer.points === 1 ? 'point' : 'points'}
        </span>
      </div>

      <h3 className="mt-3 text-sm font-semibold leading-relaxed text-fg">
        {answer.prompt}
      </h3>

      {answer.source_reference && (
        <div className="mt-3">
          <SourceReference reference={answer.source_reference} showExcerpt />
        </div>
      )}

      <dl className="mt-3 grid gap-2 text-sm">
        <div>
          <dt className="text-xs font-medium uppercase tracking-wide text-muted">
            Your answer
          </dt>
          <dd
            className={`mt-0.5 break-words ${
              answer.grading_status === 'correct'
                ? 'text-success'
                : answer.grading_status === 'incorrect'
                  ? 'text-error'
                  : 'text-fg'
            }`}
          >
            {formatAnswer(answer.submitted_answer)}
          </dd>
        </div>
        <div>
          <dt className="text-xs font-medium uppercase tracking-wide text-muted">
            Correct answer
          </dt>
          <dd className="mt-0.5 break-words font-medium text-fg">
            {formatAnswer(answer.correct_answer)}
          </dd>
        </div>
        <div>
          <dt className="text-xs font-medium uppercase tracking-wide text-muted">
            Explanation
          </dt>
          <dd className="mt-0.5 leading-relaxed text-fg">{answer.explanation}</dd>
        </div>
        <div>
          <dt className="text-xs font-medium uppercase tracking-wide text-muted">
            Grading
          </dt>
          <dd className="mt-0.5 text-xs leading-relaxed text-muted">
            {GRADING_METHOD_LABELS[answer.grading_method]}
            {answer.feedback ? ` — ${answer.feedback}` : ''}
          </dd>
        </div>
      </dl>

      {answer.grading_status === 'needs_review' && (
        <p className="mt-3 rounded-xl border border-warning/30 bg-warning/5 p-3 text-xs leading-relaxed text-fg">
          This response could not be graded reliably, so it was not counted as correct or
          incorrect and no overall percentage is shown while review is pending.
        </p>
      )}

      {answer.grading_status === 'incorrect' && (
        <div className="mt-4 border-t border-border pt-3">
          {explanation ? (
            <div className="rounded-xl border border-primary/20 bg-primary/5 p-3.5">
              <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-primary">
                <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                AI mistake explanation
              </p>
              <p className="mt-1.5 text-sm leading-relaxed text-fg">
                {explanation.explanation}
              </p>
              <p className="mt-2 text-sm leading-relaxed text-fg">
                <span className="font-medium">Next step:</span> {explanation.next_step}
              </p>
              <p className="mt-2 text-xs text-muted">
                {explanation.grounded_in_source
                  ? 'Grounded in the stored question, answer key, and study-material excerpt.'
                  : 'Grounded in the stored question, answer key, and explanation.'}
              </p>
            </div>
          ) : (
            <>
              {explanationError && (
                <p role="alert" className="mb-2 text-xs leading-relaxed text-error">
                  {explanationError}
                </p>
              )}
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={onExplain}
                loading={explaining}
                aria-label={`Explain my mistake for question ${answer.position}`}
                leftIcon={<HelpCircle className="h-4 w-4" aria-hidden="true" />}
              >
                {explaining ? 'Generating explanation…' : 'Explain my mistake'}
              </Button>
              <p className="mt-1.5 text-xs text-muted">
                Uses AI to explain why this answer missed, grounded in this question and
                its stored material. No answer text is invented.
              </p>
            </>
          )}
        </div>
      )}
    </article>
  );
}

export function AssessmentResultsPage() {
  const { assessmentId, attemptId } = useParams<{
    assessmentId: string;
    attemptId: string;
  }>();
  const resultsQuery = useAttemptResults(
    assessmentId ?? null,
    attemptId ?? null,
  );
  const explainMutation = useExplainMistake();

  const [explanations, setExplanations] = useState<
    Record<string, MistakeExplanationResponse>
  >({});
  const [explanationErrors, setExplanationErrors] = useState<Record<string, string>>({});
  const [explainingId, setExplainingId] = useState<string | null>(null);

  const handleExplain = async (questionId: string) => {
    if (!assessmentId || !attemptId) return;
    setExplainingId(questionId);
    setExplanationErrors((previous) => {
      const next = { ...previous };
      delete next[questionId];
      return next;
    });
    try {
      const response = await explainMutation.mutateAsync({
        assessmentId,
        attemptId,
        questionId,
      });
      setExplanations((previous) => ({ ...previous, [questionId]: response }));
    } catch (error) {
      setExplanationErrors((previous) => ({
        ...previous,
        [questionId]: learningErrorMessage(
          error,
          'The AI explanation is unavailable right now. Please try again later.',
        ),
      }));
    } finally {
      setExplainingId(null);
    }
  };

  if (!assessmentId || !attemptId) {
    return (
      <ErrorState
        title="Results not found"
        message="This results link is missing an assessment or attempt identifier."
      />
    );
  }

  if (resultsQuery.isLoading) {
    return <PageLoader label="Loading your results…" />;
  }

  if (resultsQuery.isError || !resultsQuery.data) {
    return (
      <div className="space-y-4">
        <Link
          to="/assessments"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-primary hover:underline"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to assessments
        </Link>
        <ErrorState
          title={learningErrorTitle(
            resultsQuery.error,
            "We couldn't load these results",
          )}
          message={learningErrorMessage(
            resultsQuery.error,
            'The results are unavailable. The attempt may not exist or may not have been submitted yet.',
          )}
          onRetry={() => void resultsQuery.refetch()}
        />
      </div>
    );
  }

  const results = resultsQuery.data;
  const reward = results.gamification;
  const scoreIsProvisional =
    results.percentage == null && results.needs_review_count > 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <Link
          to="/assessments"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-primary hover:underline"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to assessments
        </Link>
        <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
          <Link
            to={`/assessments/${results.assessment_id}`}
            className="font-medium text-primary hover:underline"
          >
            Open assessment
          </Link>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            loading={resultsQuery.isFetching}
            onClick={() => void resultsQuery.refetch()}
            leftIcon={<RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />}
          >
            Refresh results
          </Button>
        </div>
      </div>

      <Card>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="success">Submitted</Badge>
              <Badge tone="primary">{SOURCE_TYPE_LABELS[results.source_type]}</Badge>
            </div>
            <h1 className="mt-2 text-xl font-semibold tracking-tight text-fg sm:text-2xl">
              {results.assessment_title}
            </h1>
            <p className="mt-1 text-sm text-muted">
              {results.topics.length > 0
                ? `Topics: ${results.topics.join(', ')}`
                : 'General topics'}
            </p>
            <p className="mt-1 text-xs text-muted">
              Submitted {formatDateTime(results.submitted_at)} · Completed in{' '}
              {formatCompletionTime(results.completion_time_seconds)}
            </p>
          </div>
          <div className="shrink-0 text-left sm:text-right">
            <p className="text-xs font-medium uppercase tracking-wide text-muted">
              {scoreIsProvisional ? 'Provisional score' : 'Overall score'}
            </p>
            <p className="mt-1 text-3xl font-semibold tracking-tight text-fg">
              {results.percentage != null
                ? formatPercentage(results.percentage)
                : 'Pending review'}
            </p>
            <p className="mt-1 text-xs text-muted">
              {results.score_points} / {results.max_points} points scored
            </p>
          </div>
        </div>

        {scoreIsProvisional && (
          <p className="mt-4 rounded-xl border border-warning/30 bg-warning/5 p-3 text-xs leading-relaxed text-fg">
            {results.needs_review_count}{' '}
            {results.needs_review_count === 1 ? 'answer needs' : 'answers need'} review,
            so an overall percentage is not shown yet. Counts and points from reliably
            graded answers are still real and recorded.
          </p>
        )}

        <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-xl border border-border p-3.5">
            <p className="flex items-center gap-1.5 text-xs font-medium text-muted">
              <CheckCircle2 className="h-4 w-4 text-success" aria-hidden="true" />
              Correct
            </p>
            <p className="mt-1 text-2xl font-semibold text-fg">
              {results.correct_count}
            </p>
            <p className="text-xs text-muted">of {results.total_questions} questions</p>
          </div>
          <div className="rounded-xl border border-border p-3.5">
            <p className="flex items-center gap-1.5 text-xs font-medium text-muted">
              <XCircle className="h-4 w-4 text-error" aria-hidden="true" />
              Incorrect
            </p>
            <p className="mt-1 text-2xl font-semibold text-fg">
              {results.incorrect_count}
            </p>
            <p className="text-xs text-muted">
              answered {results.answered_count} of {results.total_questions}
            </p>
          </div>
          <div className="rounded-xl border border-border p-3.5">
            <p className="flex items-center gap-1.5 text-xs font-medium text-muted">
              <HelpCircle className="h-4 w-4 text-muted" aria-hidden="true" />
              Unanswered
            </p>
            <p className="mt-1 text-2xl font-semibold text-fg">
              {results.unanswered_count}
            </p>
            <p className="text-xs text-muted">
              {results.needs_review_count > 0
                ? `${results.needs_review_count} need review`
                : 'No answers need review'}
            </p>
          </div>
          <div className="rounded-xl border border-border p-3.5">
            <p className="flex items-center gap-1.5 text-xs font-medium text-muted">
              <Clock className="h-4 w-4 text-primary" aria-hidden="true" />
              Time taken
            </p>
            <p className="mt-1 text-2xl font-semibold text-fg">
              {formatCompletionTime(results.completion_time_seconds)}
            </p>
            <p className="text-xs text-muted">Recorded on the server</p>
          </div>
        </div>
      </Card>

      <Card>
        <CardHeader
          title="Rewards from this attempt"
          description="XP and achievements are awarded once on the server after a real submission."
        />
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="text-xs font-medium uppercase tracking-wide text-muted">
              XP awarded
            </p>
            <p className="mt-1 text-2xl font-semibold text-primary">
              +{reward.xp_awarded} XP
            </p>
            <p className="mt-1 text-xs text-muted">
              Total XP: {reward.total_xp} · Level {reward.level}: {reward.level_title}
            </p>
            {reward.leveled_up && (
              <p className="mt-2 inline-flex items-center gap-1.5 rounded-lg bg-success/10 px-2.5 py-1 text-xs font-medium text-success">
                <Award className="h-3.5 w-3.5" aria-hidden="true" />
                Level up from level {reward.previous_level} to level {reward.level}!
              </p>
            )}
          </div>
          <Link
            to="/gamification"
            className="inline-flex shrink-0 items-center gap-1.5 self-start rounded-xl border border-border bg-card px-3.5 py-2 text-sm font-medium text-fg transition-colors hover:bg-surface sm:self-auto"
          >
            <Award className="h-4 w-4" aria-hidden="true" />
            View XP & badges
          </Link>
        </div>

        <div className="mt-4">
          {reward.new_achievements.length > 0 ? (
            <>
              <p className="text-sm font-medium text-fg">New achievements unlocked</p>
              <ul className="mt-2 grid gap-2 sm:grid-cols-2" aria-label="New achievements">
                {reward.new_achievements.map((achievement) => (
                  <li
                    key={achievement.id}
                    className="rounded-xl border border-success/30 bg-success/5 p-3"
                  >
                    <p className="text-sm font-semibold text-fg">{achievement.name}</p>
                    <p className="mt-0.5 text-xs leading-relaxed text-muted">
                      {achievement.description}
                    </p>
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p className="text-xs text-muted">
              No new achievements unlocked on this attempt. Previously earned badges are
              shown on the gamification page.
            </p>
          )}
        </div>
      </Card>

      <Card>
        <CardHeader
          title="Topic performance"
          description="Accuracy by topic from this attempt's graded answers. Bars appear only with enough graded evidence."
        />
        {results.topic_performance.length === 0 ? (
          <EmptyState
            compact
            icon={Target}
            title="No topic breakdown for this attempt"
            description="Questions in this attempt had no topic labels, so topic-level performance cannot be calculated."
          />
        ) : (
          <ul className="space-y-4" aria-label="Attempt topic performance">
            {results.topic_performance.map((topic) => {
              const hasEnoughEvidence = topic.graded >= 3 && topic.accuracy != null;
              return (
                <li key={topic.topic} className="rounded-xl border border-border p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-sm font-semibold text-fg">{topic.topic}</h3>
                    <p className="text-xs text-muted">
                      {topic.correct} correct · {topic.incorrect} incorrect
                      {topic.needs_review > 0 &&
                        ` · ${topic.needs_review} needs review`}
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
                          className="h-full rounded-full bg-primary"
                          style={{
                            width: `${Math.round((topic.accuracy ?? 0) * 100)}%`,
                          }}
                        />
                      </div>
                    </div>
                  ) : (
                    <p className="mt-2 text-xs text-muted">
                      {topic.graded} graded{' '}
                      {topic.graded === 1 ? 'answer' : 'answers'} — not enough to
                      visualise accuracy for this topic yet.
                    </p>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </Card>

      <section aria-labelledby="answer-review-heading" className="space-y-3">
        <div>
          <h2
            id="answer-review-heading"
            className="text-base font-semibold tracking-tight text-fg"
          >
            Answer review
          </h2>
          <p className="mt-0.5 text-sm text-muted">
            Every question from this submitted attempt with your answer, the correct
            answer, and the stored explanation.
          </p>
        </div>
        {results.answers.length === 0 ? (
          <EmptyState
            icon={HelpCircle}
            title="No answer records"
            description="This submitted attempt has no stored question answers to review."
          />
        ) : (
          <div className="space-y-4">
            {results.answers.map((answer) => (
              <AnswerReviewCard
                key={answer.question_id}
                answer={answer}
                explanation={explanations[answer.question_id]}
                explanationError={explanationErrors[answer.question_id]}
                explaining={explainingId === answer.question_id}
                onExplain={() => void handleExplain(answer.question_id)}
              />
            ))}
          </div>
        )}
      </section>

      {explainMutation.isPending && (
        <p role="status" className="flex items-center gap-2 text-xs text-muted">
          <Spinner className="h-4 w-4" />
          Asking AI for a grounded explanation…
        </p>
      )}
    </div>
  );
}
