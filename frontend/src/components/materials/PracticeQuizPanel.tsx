import { useMemo, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import {
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ClipboardList,
  Plus,
  RotateCcw,
  Send,
  XCircle,
} from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { Spinner } from '@/components/common/Spinner';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { documentPracticeQueryKey, useDocumentPracticeQuestions } from '@/hooks/useDocuments';
import { useProfile } from '@/hooks/useProfile';
import { api } from '@/services/api';
import type {
  Language,
  PracticeSubmitResponse,
  QuestionType,
  StudyDocument,
} from '@/types/api';
import {
  QUESTION_TYPE_LABELS,
  errorMessage,
  sourceLocation,
} from '@/utils/materials';

const QUESTION_TYPES: QuestionType[] = ['mcq', 'short_answer', 'conceptual', 'revision'];

const QUESTION_TYPE_SHORT: Record<QuestionType, string> = {
  mcq: 'Multiple choice',
  short_answer: 'Short answer',
  conceptual: 'Conceptual',
  revision: 'Revision',
};

export function PracticeQuizPanel({ document }: { document: StudyDocument }) {
  const { session, userId } = useAuth();
  const token = session?.access_token ?? null;
  const queryClient = useQueryClient();
  const toast = useToast();
  const { data: profile } = useProfile();

  const [count, setCount] = useState(5);
  const [language, setLanguage] = useState<Language>(profile?.preferred_language ?? 'en');
  const [questionTypes, setQuestionTypes] = useState<QuestionType[]>(['mcq', 'short_answer']);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [currentIndex, setCurrentIndex] = useState(0);
  const [result, setResult] = useState<PracticeSubmitResponse | null>(null);

  const questionsQuery = useDocumentPracticeQuestions(document.id);
  const questions = useMemo(
    () => questionsQuery.data?.items ?? [],
    [questionsQuery.data?.items],
  );

  const refresh = () =>
    queryClient.invalidateQueries({
      queryKey: documentPracticeQueryKey(userId, document.id),
    });

  const generateMutation = useMutation({
    mutationFn: () =>
      api.generatePracticeQuestions(token as string, document.id, {
        count,
        language,
        question_types: questionTypes,
      }),
    onSuccess: (response) => {
      void refresh();
      setAnswers({});
      setCurrentIndex(0);
      setResult(null);
      const parts = [`${response.created_count} new question${response.created_count === 1 ? '' : 's'} added`];
      if (response.skipped_count > 0) {
        parts.push(`${response.skipped_count} duplicate${response.skipped_count === 1 ? '' : 's'} skipped`);
      }
      toast.success('Practice questions ready', `${parts.join(' · ')}.`);
    },
    onError: (error) => toast.error('Could not generate practice questions', errorMessage(error)),
  });

  const submitMutation = useMutation({
    mutationFn: () =>
      api.submitPracticeAnswers(
        token as string,
        document.id,
        questions.map((question) => ({
          question_id: question.id,
          answer: (answers[question.id] ?? '').trim(),
        })),
      ),
    onSuccess: (response) => {
      setResult(response);
      toast.success('Answers submitted', 'Your auto-graded score and explanations are ready.');
    },
    onError: (error) => toast.error('Could not submit answers', errorMessage(error)),
  });

  const toggleType = (type: QuestionType) => {
    setQuestionTypes((current) =>
      current.includes(type) ? current.filter((item) => item !== type) : [...current, type],
    );
  };

  const safeIndex = questions.length === 0 ? 0 : Math.min(currentIndex, questions.length - 1);
  const current = questions[safeIndex] ?? null;
  const currentAnswer = current ? answers[current.id] ?? '' : '';
  const allAnswered =
    questions.length > 0 &&
    questions.every((question) => (answers[question.id] ?? '').trim().length > 0);
  const busy = generateMutation.isPending;
  const source = current
    ? sourceLocation(document.file_type, current.page_number, current.slide_number)
    : null;

  const setAnswer = (questionId: string, value: string) => {
    setAnswers((previous) => ({ ...previous, [questionId]: value }));
  };

  const resetQuiz = () => {
    setAnswers({});
    setCurrentIndex(0);
    setResult(null);
  };

  const questionsById = new Map(questions.map((question) => [question.id, question]));

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <h3 className="text-base font-semibold text-fg">Practice questions</h3>
          <p className="mt-0.5 text-sm text-muted">
            Practice material generated from this document — these are not real exam
            questions. Correct answers are revealed only after you submit.
          </p>
        </div>

        <div className="flex flex-wrap items-end gap-2">
          <label className="text-xs font-medium text-muted">
            <span className="mb-1 block">Questions</span>
            <select
              aria-label="Number of practice questions"
              value={count}
              onChange={(event) => setCount(Number(event.target.value))}
              disabled={busy}
              className="rounded-lg border border-border bg-card px-2.5 py-1.5 text-xs font-medium text-fg focus:border-primary disabled:opacity-60"
            >
              {[5, 10, 15].map((value) => (
                <option key={value} value={value}>
                  {value}
                </option>
              ))}
            </select>
          </label>
          <label className="text-xs font-medium text-muted">
            <span className="mb-1 block">Language</span>
            <select
              aria-label="Practice question language"
              value={language}
              onChange={(event) => setLanguage(event.target.value as Language)}
              disabled={busy}
              className="rounded-lg border border-border bg-card px-2.5 py-1.5 text-xs font-medium text-fg focus:border-primary disabled:opacity-60"
            >
              <option value="en">English</option>
              <option value="ta">தமிழ் (Tamil)</option>
            </select>
          </label>
          <Button
            type="button"
            onClick={() => generateMutation.mutate()}
            loading={generateMutation.isPending}
            disabled={busy || questionTypes.length === 0}
            leftIcon={!generateMutation.isPending ? <Plus className="h-4 w-4" aria-hidden="true" /> : undefined}
          >
            {generateMutation.isPending
              ? 'Generating…'
              : questions.length > 0
                ? 'Generate more'
                : 'Generate practice questions'}
          </Button>
        </div>
      </div>

      <fieldset className="rounded-xl border border-border bg-bg/30 px-3.5 py-3">
        <legend className="px-1 text-xs font-medium text-muted">Question types</legend>
        <div className="flex flex-wrap gap-x-5 gap-y-2">
          {QUESTION_TYPES.map((type) => (
            <label key={type} className="inline-flex items-center gap-2 text-sm text-fg">
              <input
                type="checkbox"
                checked={questionTypes.includes(type)}
                onChange={() => toggleType(type)}
                disabled={busy}
                className="h-4 w-4 rounded border-border text-primary focus:ring-primary"
              />
              {QUESTION_TYPE_LABELS[type]}
            </label>
          ))}
        </div>
        {questionTypes.length === 0 && (
          <p className="mt-2 text-xs text-error">Select at least one question type.</p>
        )}
      </fieldset>

      {questionsQuery.isLoading ? (
        <div className="flex items-center gap-2 py-8 text-sm text-muted" role="status">
          <Spinner className="h-4 w-4" />
          Loading practice questions…
        </div>
      ) : questionsQuery.isError ? (
        <ErrorState
          title="We couldn't load your practice questions"
          message={errorMessage(questionsQuery.error)}
          onRetry={() => void questionsQuery.refetch()}
        />
      ) : questions.length === 0 ? (
        <EmptyState
          icon={ClipboardList}
          title="No practice questions yet"
          description="Generate multiple-choice, short-answer, conceptual or revision questions from this document. Duplicate questions are skipped."
        />
      ) : result ? (
        <div className="space-y-4">
          <section
            aria-label="Practice results"
            className="rounded-2xl border border-border bg-bg/40 p-5 sm:p-6"
          >
            <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wide text-muted">
                  Your result
                </p>
                {result.auto_graded_total > 0 ? (
                  <p className="mt-1 text-2xl font-semibold text-fg" data-testid="auto-score">
                    {result.auto_graded_correct} / {result.auto_graded_total} correct
                  </p>
                ) : (
                  <p className="mt-1 text-lg font-semibold text-fg">No auto-graded questions</p>
                )}
                <p className="mt-1 text-sm text-muted">
                  {result.auto_graded_total > 0
                    ? 'The score counts only auto-graded multiple-choice questions.'
                    : 'This set contained only open-ended questions.'}{' '}
                  {result.self_review_total > 0
                    ? `${result.self_review_total} open-ended answer${
                        result.self_review_total === 1 ? ' was' : 's were'
                      } not auto-graded — compare each one with the model answer below.`
                    : ''}
                </p>
              </div>
              <Button
                type="button"
                variant="secondary"
                onClick={resetQuiz}
                leftIcon={<RotateCcw className="h-4 w-4" aria-hidden="true" />}
              >
                Try again
              </Button>
            </div>
          </section>

          <ol className="space-y-3">
            {result.results.map((item, index) => {
              const question = questionsById.get(item.question_id);
              const isAuto = item.grading === 'auto';
              return (
                <li
                  key={item.question_id}
                  className="rounded-2xl border border-border bg-card p-4 sm:p-5"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="flex min-w-0 items-start gap-2.5">
                      <span className="mt-0.5 text-xs font-semibold tabular-nums text-muted">
                        Q{index + 1}
                      </span>
                      <p className="min-w-0 text-sm font-semibold text-fg">
                        {question?.question ?? 'Practice question'}
                      </p>
                    </div>
                    {isAuto ? (
                      item.is_correct ? (
                        <Badge tone="success">
                          <CheckCircle2 className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
                          Correct
                        </Badge>
                      ) : (
                        <Badge tone="danger">
                          <XCircle className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
                          Incorrect
                        </Badge>
                      )
                    ) : (
                      <Badge tone="warning">Self-review</Badge>
                    )}
                  </div>

                  <dl className="mt-3 space-y-2 text-sm">
                    <div>
                      <dt className="text-xs font-medium uppercase tracking-wide text-muted">
                        Your answer
                      </dt>
                      <dd className="mt-0.5 whitespace-pre-wrap text-fg">
                        {item.submitted_answer || 'No answer given'}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-xs font-medium uppercase tracking-wide text-muted">
                        {isAuto ? 'Correct answer' : 'Model answer'}
                      </dt>
                      <dd className="mt-0.5 whitespace-pre-wrap text-fg">{item.correct_answer}</dd>
                    </div>
                    <div>
                      <dt className="text-xs font-medium uppercase tracking-wide text-muted">
                        Explanation
                      </dt>
                      <dd className="mt-0.5 text-muted">{item.explanation}</dd>
                    </div>
                  </dl>
                </li>
              );
            })}
          </ol>
        </div>
      ) : current ? (
        <section
          aria-label="Practice question"
          className="rounded-2xl border border-border bg-bg/40 p-5 sm:p-6"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-medium text-muted" role="status" aria-live="polite">
              Question {safeIndex + 1} of {questions.length}
            </span>
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge tone="neutral">{QUESTION_TYPE_SHORT[current.question_type]}</Badge>
              <Badge tone="neutral">{current.difficulty}</Badge>
              {current.topic && <Badge tone="primary">{current.topic}</Badge>}
              {source && <Badge tone="primary">{source}</Badge>}
            </div>
          </div>

          <div
            className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-surface"
            role="progressbar"
            aria-label="Quiz progress"
            aria-valuemin={1}
            aria-valuemax={questions.length}
            aria-valuenow={safeIndex + 1}
          >
            <div
              className="h-full rounded-full bg-primary transition-[width] duration-200"
              style={{ width: `${((safeIndex + 1) / questions.length) * 100}%` }}
            />
          </div>

          <h4 className="mt-4 text-base font-semibold leading-relaxed text-fg">
            {current.question}
          </h4>

          {current.question_type === 'mcq' ? (
            <fieldset className="mt-4 space-y-2">
              <legend className="sr-only">Choose one answer</legend>
              {(current.options ?? []).map((option) => (
                <label
                  key={option}
                  className={[
                    'flex cursor-pointer items-start gap-3 rounded-xl border px-3.5 py-3 text-sm transition-colors',
                    currentAnswer === option
                      ? 'border-primary bg-primary/10 text-fg'
                      : 'border-border bg-card text-fg hover:border-primary/40',
                  ].join(' ')}
                >
                  <input
                    type="radio"
                    name={`practice-question-${current.id}`}
                    value={option}
                    checked={currentAnswer === option}
                    onChange={() => setAnswer(current.id, option)}
                    className="mt-0.5 h-4 w-4 border-border text-primary focus:ring-primary"
                  />
                  <span className="min-w-0 flex-1">{option}</span>
                </label>
              ))}
            </fieldset>
          ) : (
            <div className="mt-4">
              <label
                htmlFor={`practice-answer-${current.id}`}
                className="mb-1.5 block text-xs font-medium text-muted"
              >
                Your answer
              </label>
              <textarea
                id={`practice-answer-${current.id}`}
                value={currentAnswer}
                onChange={(event) => setAnswer(current.id, event.target.value)}
                rows={4}
                maxLength={4000}
                placeholder="Write your answer in your own words…"
                className="input-base resize-y"
              />
              <p className="mt-1 text-[11px] text-muted">
                Open-ended answers are not auto-graded; after submitting you will compare your
                answer with a model answer.
              </p>
            </div>
          )}

          <div className="mt-5 flex flex-wrap items-center justify-between gap-2">
            <Button
              type="button"
              variant="secondary"
              onClick={() => setCurrentIndex(Math.max(0, safeIndex - 1))}
              disabled={safeIndex === 0 || submitMutation.isPending}
              leftIcon={<ChevronLeft className="h-4 w-4" aria-hidden="true" />}
            >
              Previous
            </Button>

            {safeIndex < questions.length - 1 ? (
              <Button
                type="button"
                onClick={() => setCurrentIndex(Math.min(questions.length - 1, safeIndex + 1))}
                disabled={currentAnswer.trim().length === 0}
              >
                Next
                <ChevronRight className="h-4 w-4" aria-hidden="true" />
              </Button>
            ) : (
              <Button
                type="button"
                onClick={() => submitMutation.mutate()}
                loading={submitMutation.isPending}
                disabled={!allAnswered}
                leftIcon={!submitMutation.isPending ? <Send className="h-4 w-4" aria-hidden="true" /> : undefined}
              >
                {submitMutation.isPending ? 'Checking answers…' : 'Submit answers'}
              </Button>
            )}
          </div>
          {safeIndex === questions.length - 1 && !allAnswered && (
            <p className="mt-2 text-right text-xs text-muted">
              Answer every question to submit the quiz.
            </p>
          )}
        </section>
      ) : null}

      {generateMutation.error && (
        <div
          role="alert"
          className="rounded-xl border border-error/30 bg-error/5 px-3.5 py-2.5 text-sm text-error"
        >
          {errorMessage(generateMutation.error)}
        </div>
      )}
      {submitMutation.error && (
        <div
          role="alert"
          className="rounded-xl border border-error/30 bg-error/5 px-3.5 py-2.5 text-sm text-error"
        >
          {errorMessage(submitMutation.error)}
        </div>
      )}
    </div>
  );
}
