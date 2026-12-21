import { useEffect, useRef, useState } from 'react';
import { Link, Navigate, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  ClipboardCheck,
  FileText,
  Flag,
  Send,
} from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { Card } from '@/components/common/Card';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { PageLoader } from '@/components/common/Spinner';
import {
  useAssessmentDetail,
  useAttemptTake,
  useStartAttempt,
  useSubmitAttempt,
} from '@/hooks/useAssessments';
import { useFocusTrap } from '@/hooks/useFocusTrap';
import type {
  AnswerValue,
  AssessmentQuestionPublicOut,
  AttemptSubmitAnswer,
  AttemptTakeOut,
} from '@/types/api';
import {
  DIFFICULTY_LABELS,
  QUESTION_TYPE_LABELS,
  SOURCE_TYPE_LABELS,
  learningErrorMessage,
  learningErrorTitle,
} from '@/utils/learning';
import { formatDateTime } from '@/utils/resources';

const DRAFT_PREFIX = 'brainbridge:assessment-draft:';

function draftKey(attemptId: string): string {
  return `${DRAFT_PREFIX}${attemptId}`;
}

function loadDraft(
  attemptId: string,
  questions: AssessmentQuestionPublicOut[],
): Record<string, AnswerValue> {
  try {
    const raw = window.localStorage.getItem(draftKey(attemptId));
    if (!raw) return {};
    const parsed: unknown = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return {};
    const result: Record<string, AnswerValue> = {};
    for (const question of questions) {
      const value = (parsed as Record<string, unknown>)[question.id];
      if (typeof value === 'string') {
        result[question.id] = value;
      } else if (
        Array.isArray(value) &&
        value.every((item) => typeof item === 'string')
      ) {
        result[question.id] = value as string[];
      }
    }
    return result;
  } catch {
    return {};
  }
}

function persistDraft(attemptId: string, answers: Record<string, AnswerValue>): void {
  try {
    window.localStorage.setItem(draftKey(attemptId), JSON.stringify(answers));
  } catch {
    /* localStorage may be unavailable; answers remain in memory */
  }
}

function clearDraft(attemptId: string): void {
  try {
    window.localStorage.removeItem(draftKey(attemptId));
  } catch {
    /* ignore */
  }
}

function isAnswered(value: AnswerValue | undefined): boolean {
  if (typeof value === 'string') return value.trim().length > 0;
  if (Array.isArray(value)) return value.length > 0;
  return false;
}

function optionsFor(question: AssessmentQuestionPublicOut): string[] {
  if (question.question_type === 'true_false') {
    if (
      Array.isArray(question.options) &&
      question.options.length === 2 &&
      question.options.every((item) => typeof item === 'string')
    ) {
      return question.options;
    }
    return ['True', 'False'];
  }
  return Array.isArray(question.options) ? question.options : [];
}

function AnswerInput({
  question,
  value,
  onChange,
  disabled,
}: {
  question: AssessmentQuestionPublicOut;
  value: AnswerValue | undefined;
  onChange: (value: AnswerValue) => void;
  disabled: boolean;
}) {
  if (question.question_type === 'short_answer') {
    const text = typeof value === 'string' ? value : '';
    return (
      <div>
        <label htmlFor={`answer-${question.id}`} className="label-base">
          Your answer
        </label>
        <textarea
          id={`answer-${question.id}`}
          name={`answer-${question.id}`}
          rows={4}
          maxLength={4000}
          value={text}
          onChange={(event) => onChange(event.target.value)}
          disabled={disabled}
          className="input-base resize-y"
          aria-describedby={`answer-${question.id}-hint`}
          placeholder="Write your answer here."
        />
        <p id={`answer-${question.id}-hint`} className="mt-1.5 text-xs text-muted">
          {text.length}/4000 characters. Exact matches are graded automatically; other
          answers are evaluated semantically and flagged for review if the grader is
          uncertain or unavailable.
        </p>
      </div>
    );
  }

  const options = optionsFor(question);
  const multiple = question.question_type === 'multiple_select';
  const selectedList = Array.isArray(value) ? value : [];

  return (
    <fieldset disabled={disabled} className="space-y-2">
      <legend className="sr-only">
        {multiple ? 'Select all correct options' : 'Select one option'}
      </legend>
      {multiple && (
        <p className="text-xs text-muted">Select all options that apply.</p>
      )}
      {options.map((option, index) => {
        const id = `${question.id}-option-${index}`;
        const checked = multiple
          ? selectedList.includes(option)
          : typeof value === 'string' && value === option;
        return (
          <label
            key={`${option}-${index}`}
            htmlFor={id}
            className={`flex cursor-pointer items-start gap-3 rounded-xl border p-3 text-sm transition-colors ${
              checked
                ? 'border-primary bg-primary/5 text-fg'
                : 'border-border bg-card text-fg hover:bg-surface'
            }`}
          >
            <input
              id={id}
              type={multiple ? 'checkbox' : 'radio'}
              name={`question-${question.id}`}
              value={option}
              checked={checked}
              disabled={disabled}
              onChange={(event) => {
                if (multiple) {
                  if (event.target.checked) {
                    onChange([...selectedList.filter((item) => item !== option), option]);
                  } else {
                    onChange(selectedList.filter((item) => item !== option));
                  }
                } else {
                  onChange(option);
                }
              }}
              className="mt-0.5 h-4 w-4 shrink-0 border-border text-primary focus:ring-primary"
            />
            <span className="min-w-0 break-words">{option}</span>
          </label>
        );
      })}
    </fieldset>
  );
}

export function AssessmentTakePage() {
  const { assessmentId } = useParams<{ assessmentId: string }>();
  const [searchParams] = useSearchParams();
  const attemptParam = searchParams.get('attempt');
  const navigate = useNavigate();

  const detailQuery = useAssessmentDetail(assessmentId ?? null);
  const existingAttemptQuery = useAttemptTake(
    assessmentId ?? null,
    attemptParam,
    Boolean(attemptParam),
  );
  const startAttempt = useStartAttempt();
  const submitAttempt = useSubmitAttempt();

  const [startedAttempt, setStartedAttempt] = useState<AttemptTakeOut | null>(null);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [answers, setAnswers] = useState<Record<string, AnswerValue>>({});
  const [confirmOpen, setConfirmOpen] = useState(false);
  const confirmButtonRef = useRef<HTMLButtonElement>(null);
  const confirmDialogRef = useRef<HTMLDivElement>(null);

  const attempt =
    startedAttempt ??
    (attemptParam && existingAttemptQuery.data ? existingAttemptQuery.data : null);

  // Load a stored draft whenever a different attempt becomes active.
  const activeAttemptId = attempt?.id ?? null;
  useEffect(() => {
    if (!attempt || attempt.status !== 'in_progress') return;
    setCurrentIndex(0);
    setAnswers(loadDraft(attempt.id, attempt.questions));
    setConfirmOpen(false);
    // Only re-initialise when the attempt identity changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeAttemptId]);

  useEffect(() => {
    if (!attempt) return;
    const handler = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', handler);
    return () => window.removeEventListener('beforeunload', handler);
  }, [attempt]);

  useFocusTrap(confirmOpen, confirmDialogRef, {
    initialFocusRef: confirmButtonRef,
    onEscape: () => {
      if (!submitAttempt.isPending) setConfirmOpen(false);
    },
  });

  if (!assessmentId) {
    return (
      <ErrorState
        title="Assessment not found"
        message="This assessment link is missing an identifier. Return to your assessments and try again."
      />
    );
  }

  if (attemptParam && existingAttemptQuery.isLoading) {
    return <PageLoader label="Loading your attempt…" />;
  }

  if (attemptParam && existingAttemptQuery.isError) {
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
            existingAttemptQuery.error,
            "We couldn't load this attempt",
          )}
          message={learningErrorMessage(existingAttemptQuery.error)}
          onRetry={() => void existingAttemptQuery.refetch()}
        />
      </div>
    );
  }

  if (attempt?.status === 'submitted' && attempt.submitted_at) {
    return (
      <Navigate
        to={`/assessments/${attempt.assessment_id}/results/${attempt.id}`}
        replace
      />
    );
  }

  if (detailQuery.isLoading && !attempt) {
    return <PageLoader label="Loading assessment…" />;
  }

  if (detailQuery.isError && !attempt) {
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
            detailQuery.error,
            "We couldn't load this assessment",
          )}
          message={learningErrorMessage(detailQuery.error)}
          onRetry={() => void detailQuery.refetch()}
        />
      </div>
    );
  }

  const assessment = detailQuery.data ?? null;

  const handleStart = async () => {
    try {
      const started = await startAttempt.mutateAsync(assessmentId);
      if (started.status === 'submitted' && started.submitted_at) {
        navigate(`/assessments/${started.assessment_id}/results/${started.id}`, {
          replace: true,
        });
        return;
      }
      setStartedAttempt(started);
    } catch {
      // Error surfaced through mutation state below.
    }
  };

  // Overview before an attempt is active.
  if (!attempt) {
    if (!assessment) return null;
    return (
      <div className="space-y-6">
        <Link
          to="/assessments"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-primary hover:underline"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to assessments
        </Link>

        <Card>
          <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone="primary">
                  {SOURCE_TYPE_LABELS[assessment.source_type]}
                </Badge>
                <Badge tone="neutral">{DIFFICULTY_LABELS[assessment.difficulty]}</Badge>
                <Badge tone="neutral">
                  {assessment.question_count}{' '}
                  {assessment.question_count === 1 ? 'question' : 'questions'}
                </Badge>
                <Badge tone="neutral">Self-paced · no time limit</Badge>
              </div>
              <h1 className="mt-3 text-xl font-semibold tracking-tight text-fg sm:text-2xl">
                {assessment.title}
              </h1>
              {assessment.description && (
                <p className="mt-1 text-sm text-muted">{assessment.description}</p>
              )}
              <p className="mt-3 text-sm leading-relaxed text-fg">
                {assessment.instructions}
              </p>
              <dl className="mt-4 grid gap-2 text-sm sm:grid-cols-2">
                <div>
                  <dt className="text-xs font-medium uppercase tracking-wide text-muted">
                    Topics
                  </dt>
                  <dd className="mt-0.5 text-fg">
                    {assessment.topics.length > 0
                      ? assessment.topics.join(', ')
                      : 'General'}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs font-medium uppercase tracking-wide text-muted">
                    Programme
                  </dt>
                  <dd className="mt-0.5 text-fg">
                    {assessment.programme ?? 'Not specified'}
                  </dd>
                </div>
                {assessment.document_filename && (
                  <div>
                    <dt className="text-xs font-medium uppercase tracking-wide text-muted">
                      Study document
                    </dt>
                    <dd className="mt-0.5 flex items-center gap-1.5 text-fg">
                      <FileText className="h-4 w-4 shrink-0" aria-hidden="true" />
                      <span className="break-all">{assessment.document_filename}</span>
                    </dd>
                  </div>
                )}
                <div>
                  <dt className="text-xs font-medium uppercase tracking-wide text-muted">
                    Created
                  </dt>
                  <dd className="mt-0.5 text-fg">
                    {formatDateTime(assessment.created_at)}
                  </dd>
                </div>
              </dl>
            </div>
          </div>

          <div className="mt-5 rounded-xl border border-border bg-surface/60 p-3.5 text-xs leading-relaxed text-muted">
            <p className="font-medium text-fg">Before you start</p>
            <ul className="mt-1 list-disc space-y-1 pl-5">
              <li>Answer at your own pace, one question at a time.</li>
              <li>Your in-progress answers are kept on this device until submission.</li>
              <li>
                Objective answers are graded automatically; written answers may be
                flagged for review instead of being given an uncertain score.
              </li>
              <li>Answers and explanations are shown only after you submit.</li>
            </ul>
          </div>

          {startAttempt.isError && (
            <div className="mt-4">
              <ErrorState
                title={learningErrorTitle(
                  startAttempt.error,
                  "We couldn't start this assessment",
                )}
                message={learningErrorMessage(startAttempt.error)}
              />
            </div>
          )}

          <div className="mt-5">
            <Button
              type="button"
              onClick={() => void handleStart()}
              loading={startAttempt.isPending}
              leftIcon={<ClipboardCheck className="h-4 w-4" aria-hidden="true" />}
            >
              {startAttempt.isPending ? 'Starting assessment…' : 'Start assessment'}
            </Button>
          </div>
        </Card>
      </div>
    );
  }

  const questions = attempt.questions;
  if (questions.length === 0) {
    return (
      <div className="space-y-4">
        <Link
          to="/assessments"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-primary hover:underline"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to assessments
        </Link>
        <EmptyState
          icon={ClipboardCheck}
          title="This assessment has no questions"
          description="It cannot be taken. Return to your assessments to generate a new one."
        />
      </div>
    );
  }

  const safeIndex = Math.min(currentIndex, questions.length - 1);
  const question = questions[safeIndex];
  const answeredCount = questions.filter((item) =>
    isAnswered(answers[item.id]),
  ).length;
  const unansweredCount = questions.length - answeredCount;
  const progressPercent = Math.round(((safeIndex + 1) / questions.length) * 100);

  const setAnswer = (questionId: string, value: AnswerValue) => {
    setAnswers((previous) => {
      const next = { ...previous, [questionId]: value };
      persistDraft(attempt.id, next);
      return next;
    });
  };

  const handleConfirmSubmit = async () => {
    const payloadAnswers: AttemptSubmitAnswer[] = [];
    for (const item of questions) {
      const value = answers[item.id];
      if (typeof value === 'string') {
        const trimmed = value.trim();
        if (trimmed) {
          payloadAnswers.push({ question_id: item.id, answer: trimmed });
        }
      } else if (Array.isArray(value) && value.length > 0) {
        payloadAnswers.push({ question_id: item.id, answer: value });
      }
    }

    try {
      const result = await submitAttempt.mutateAsync({
        assessmentId: attempt.assessment_id,
        attemptId: attempt.id,
        answers: payloadAnswers,
      });
      clearDraft(attempt.id);
      navigate(
        `/assessments/${result.assessment_id}/results/${result.attempt_id}`,
        { replace: true },
      );
    } catch {
      // The dialog stays open and shows the sanitised error with retry.
    }
  };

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
        <p className="text-xs text-muted">
          Attempt started {formatDateTime(attempt.started_at)} · saved answers stay on this
          device until you submit
        </p>
      </div>

      <Card>
        <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
          <div className="min-w-0">
            <h1 className="text-lg font-semibold tracking-tight text-fg sm:text-xl">
              {attempt.title}
            </h1>
            <p className="mt-1 text-sm leading-relaxed text-muted">
              {attempt.instructions}
            </p>
          </div>
          <div className="flex shrink-0 flex-wrap items-center gap-2">
            <Badge tone="primary">{QUESTION_TYPE_LABELS[question.question_type]}</Badge>
            <Badge tone="neutral">{DIFFICULTY_LABELS[attempt.difficulty]}</Badge>
          </div>
        </div>

        <div className="mt-4">
          <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-sm">
            <p className="font-medium text-fg" aria-live="polite">
              Question {safeIndex + 1} of {questions.length}
            </p>
            <p className="text-xs text-muted">
              {answeredCount} of {questions.length} answered
              {unansweredCount > 0 ? ` · ${unansweredCount} unanswered` : ''}
            </p>
          </div>
          <div
            className="h-2 overflow-hidden rounded-full bg-surface"
            role="progressbar"
            aria-label="Assessment progress"
            aria-valuemin={1}
            aria-valuemax={questions.length}
            aria-valuenow={safeIndex + 1}
            aria-valuetext={`Question ${safeIndex + 1} of ${questions.length}`}
          >
            <div
              className="h-full rounded-full bg-primary transition-[width] duration-300"
              style={{ width: `${progressPercent}%` }}
            />
          </div>
        </div>

        <nav aria-label="Assessment questions" className="mt-4">
          <ol className="flex flex-wrap gap-2">
            {questions.map((item, index) => {
              const answered = isAnswered(answers[item.id]);
              const current = index === safeIndex;
              return (
                <li key={item.id}>
                  <button
                    type="button"
                    onClick={() => setCurrentIndex(index)}
                    aria-current={current ? 'step' : undefined}
                    aria-label={`Question ${index + 1}, ${
                      answered ? 'answered' : 'unanswered'
                    }${current ? ', current' : ''}`}
                    className={`relative flex h-9 w-9 items-center justify-center rounded-xl border text-sm font-medium transition-colors ${
                      current
                        ? 'border-primary bg-primary text-primary-fg'
                        : answered
                          ? 'border-success/40 bg-success/10 text-success'
                          : 'border-border bg-card text-muted hover:bg-surface hover:text-fg'
                    }`}
                  >
                    {index + 1}
                    {answered && (
                      <CheckCircle2
                        className="absolute -right-1 -top-1 h-3.5 w-3.5 rounded-full bg-card text-success"
                        aria-hidden="true"
                      />
                    )}
                  </button>
                </li>
              );
            })}
          </ol>
        </nav>
      </Card>

      <Card>
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <Badge tone="primary">{QUESTION_TYPE_LABELS[question.question_type]}</Badge>
          {question.topic && <Badge tone="neutral">{question.topic}</Badge>}
          <Badge tone="neutral">
            {question.points} {question.points === 1 ? 'point' : 'points'}
          </Badge>
          {isAnswered(answers[question.id]) ? (
            <Badge tone="success">Answered</Badge>
          ) : (
            <Badge tone="warning">Not answered yet</Badge>
          )}
        </div>

        <h2 className="text-base font-semibold leading-relaxed text-fg">
          {safeIndex + 1}. {question.prompt}
        </h2>

        {question.source_reference && (
          <p className="mt-2 flex items-start gap-1.5 text-xs text-muted">
            <FileText className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span>
              Source: {question.source_reference.label}
              {question.source_reference.filename
                ? ` · ${question.source_reference.filename}`
                : ''}
            </span>
          </p>
        )}

        <div className="mt-4">
          <AnswerInput
            question={question}
            value={answers[question.id]}
            onChange={(value) => setAnswer(question.id, value)}
            disabled={submitAttempt.isPending}
          />
        </div>

        <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-border pt-4">
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              variant="secondary"
              onClick={() => setCurrentIndex(Math.max(0, safeIndex - 1))}
              disabled={safeIndex === 0 || submitAttempt.isPending}
              leftIcon={<ArrowLeft className="h-4 w-4" aria-hidden="true" />}
            >
              Previous
            </Button>
            <Button
              type="button"
              variant="secondary"
              onClick={() =>
                setCurrentIndex(Math.min(questions.length - 1, safeIndex + 1))
              }
              disabled={safeIndex === questions.length - 1 || submitAttempt.isPending}
              leftIcon={<ArrowRight className="h-4 w-4" aria-hidden="true" />}
            >
              Next
            </Button>
          </div>
          <Button
            type="button"
            variant="primary"
            onClick={() => setConfirmOpen(true)}
            disabled={submitAttempt.isPending}
            leftIcon={<Send className="h-4 w-4" aria-hidden="true" />}
          >
            Submit assessment
          </Button>
        </div>
      </Card>

      <p className="flex items-start gap-1.5 text-xs leading-relaxed text-muted">
        <Flag className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span>
          Your score, correct answers, and explanations are revealed only after you confirm
          submission. Your answers are graded on the server.
        </span>
      </p>

      {confirmOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget && !submitAttempt.isPending) {
              setConfirmOpen(false);
            }
          }}
        >
          <div
            ref={confirmDialogRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby="submit-confirm-title"
            className="surface-card w-full max-w-md p-5 sm:p-6"
          >
            <div className="flex items-start gap-3">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-warning/10 text-warning">
                <AlertTriangle className="h-5 w-5" aria-hidden="true" />
              </span>
              <div>
                <h2
                  id="submit-confirm-title"
                  className="text-base font-semibold text-fg"
                >
                  Submit this assessment?
                </h2>
                <p className="mt-1 text-sm leading-relaxed text-muted">
                  You answered {answeredCount} of {questions.length}{' '}
                  {questions.length === 1 ? 'question' : 'questions'}.
                  {unansweredCount > 0
                    ? ` ${unansweredCount} ${
                        unansweredCount === 1 ? 'question' : 'questions'
                      } will be marked unanswered.`
                    : ' Every question has an answer.'}
                </p>
                <p className="mt-2 text-sm leading-relaxed text-muted">
                  After submitting, answers are graded on the server and cannot be changed.
                </p>
              </div>
            </div>

            {submitAttempt.isError && (
              <div className="mt-4">
                <ErrorState
                  title={learningErrorTitle(
                    submitAttempt.error,
                    "We couldn't submit your assessment",
                  )}
                  message={learningErrorMessage(submitAttempt.error)}
                />
              </div>
            )}

            <div className="mt-5 flex flex-wrap justify-end gap-2">
              <Button
                type="button"
                variant="secondary"
                onClick={() => setConfirmOpen(false)}
                disabled={submitAttempt.isPending}
              >
                Cancel
              </Button>
              <Button
                ref={confirmButtonRef}
                type="button"
                onClick={() => void handleConfirmSubmit()}
                loading={submitAttempt.isPending}
              >
                {submitAttempt.isPending ? 'Submitting…' : 'Confirm submit'}
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
