import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter, Route, Routes, useParams } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ToastProvider } from '@/context/ToastContext';
import { AssessmentTakePage } from '@/pages/AssessmentTakePage';
import { ApiError } from '@/services/api';
import {
  makeAssessmentDetail,
  makeAttemptResult,
  makeAttemptTake,
} from '@/test/learningFixtures';

const apiMocks = vi.hoisted(() => ({
  getAssessment: vi.fn(),
  startAssessmentAttempt: vi.fn(),
  getAssessmentAttempt: vi.fn(),
  submitAssessmentAttempt: vi.fn(),
}));

vi.mock('@/services/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/services/api')>();
  return {
    ...actual,
    api: {
      ...actual.api,
      ...apiMocks,
    },
  };
});

vi.mock('@/context/AuthContext', () => ({
  useAuth: () => ({
    configured: true,
    initializing: false,
    session: { access_token: 'test-token' },
    userId: 'user-1',
    userEmail: 'meera@example.edu',
  }),
}));

function ResultsDestination() {
  const { assessmentId, attemptId } = useParams<{
    assessmentId: string;
    attemptId: string;
  }>();
  return <p>Results destination: {assessmentId} / {attemptId}</p>;
}

function renderTake(path: string) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, retryDelay: 0, gcTime: Infinity },
      mutations: { retry: false },
    },
  });
  return render(
    <MemoryRouter initialEntries={[path]}>
      <ToastProvider>
        <QueryClientProvider client={queryClient}>
          <Routes>
            <Route path="/assessments/:assessmentId" element={<AssessmentTakePage />} />
            <Route
              path="/assessments/:assessmentId/results/:attemptId"
              element={<ResultsDestination />}
            />
          </Routes>
        </QueryClientProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  Object.values(apiMocks).forEach((mock) => mock.mockReset());
  apiMocks.getAssessment.mockResolvedValue(makeAssessmentDetail());
  apiMocks.startAssessmentAttempt.mockResolvedValue(makeAttemptTake());
  apiMocks.getAssessmentAttempt.mockResolvedValue(makeAttemptTake());
  apiMocks.submitAssessmentAttempt.mockResolvedValue(makeAttemptResult());
});

describe('AssessmentTakePage', () => {
  it('shows the assessment overview and starts an attempt', async () => {
    const user = userEvent.setup();
    renderTake('/assessments/assessment-1');

    expect(await screen.findByRole('heading', { name: 'Operating Systems Check-in' })).toBeInTheDocument();
    expect(screen.getByText(/Answer each question at your own pace/i)).toBeInTheDocument();
    expect(screen.getByText('Operating Systems, Deadlock')).toBeInTheDocument();
    expect(screen.getByText('Operating Systems Notes.pdf')).toBeInTheDocument();
    expect(screen.getByText('Self-paced · no time limit')).toBeInTheDocument();
    // Answers are never loaded into the overview before starting.
    expect(screen.queryByText(/Which of these is a necessary condition for deadlock/i)).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Start assessment' }));

    expect(await screen.findByText('Question 1 of 4')).toBeInTheDocument();
    expect(apiMocks.startAssessmentAttempt).toHaveBeenCalledWith(
      'test-token',
      'assessment-1',
    );
    expect(screen.getByRole('heading', { name: 'Operating Systems Check-in' })).toBeInTheDocument();
    expect(screen.getByText(/Which of these is a necessary condition for deadlock/i)).toBeInTheDocument();
  });

  it('shows a start error and keeps the overview usable', async () => {
    const user = userEvent.setup();
    apiMocks.startAssessmentAttempt.mockRejectedValueOnce(
      new ApiError('Too many requests right now.', {
        status: 429,
        code: 'rate_limited',
      }),
    );

    renderTake('/assessments/assessment-1');
    await screen.findByRole('heading', { name: 'Operating Systems Check-in' });
    await user.click(screen.getByRole('button', { name: 'Start assessment' }));

    expect(await screen.findByText('Too many requests')).toBeInTheDocument();
    expect(screen.getByText('Too many requests right now.')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Operating Systems Check-in' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Start assessment' })).toBeEnabled();
  });

  it('loads an existing attempt from the query string and restores a saved draft', async () => {
    const user = userEvent.setup();
    window.localStorage.setItem(
      'brainbridge:assessment-draft:attempt-1',
      JSON.stringify({
        q1: 'Paging',
        q2: ['Cache locality'],
        q4: 'Wait-for graph',
        ignored: 42,
      }),
    );

    renderTake('/assessments/assessment-1?attempt=attempt-1');

    expect(await screen.findByText('Question 1 of 4')).toBeInTheDocument();
    expect(apiMocks.getAssessmentAttempt).toHaveBeenCalledWith(
      'test-token',
      'assessment-1',
      'attempt-1',
      expect.anything(),
    );
    expect(screen.getByRole('radio', { name: 'Paging' })).toBeChecked();
    expect(screen.getByRole('radio', { name: 'Mutual exclusion' })).not.toBeChecked();

    const nav = screen.getByRole('navigation', { name: 'Assessment questions' });
    expect(within(nav).getByRole('button', { name: 'Question 1, answered, current' })).toBeInTheDocument();
    expect(within(nav).getByRole('button', { name: 'Question 2, answered' })).toBeInTheDocument();
    expect(within(nav).getByRole('button', { name: 'Question 3, unanswered' })).toBeInTheDocument();
    expect(screen.getByText('3 of 4 answered · 1 unanswered')).toBeInTheDocument();

    await user.click(within(nav).getByRole('button', { name: 'Question 2, answered' }));
    expect(screen.getByText('Question 2 of 4')).toBeInTheDocument();
    expect(screen.getByRole('checkbox', { name: 'Cache locality' })).toBeChecked();
    expect(screen.getByRole('checkbox', { name: 'Mutual exclusion' })).not.toBeChecked();
    // Checkbox order follows the selection state, not the option order.
    expect(screen.getByText('Select all options that apply.')).toBeInTheDocument();

    await user.click(within(nav).getByRole('button', { name: 'Question 4, answered' }));
    expect(screen.getByLabelText('Your answer')).toHaveValue('Wait-for graph');
  });

  it('ignores stored draft entries with unsupported value types', async () => {
    window.localStorage.setItem(
      'brainbridge:assessment-draft:attempt-1',
      JSON.stringify({ q1: 123, q2: [1, 2], q4: ['not', 'text'] }),
    );

    renderTake('/assessments/assessment-1?attempt=attempt-1');
    expect(await screen.findByText('Question 1 of 4')).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'Mutual exclusion' })).not.toBeChecked();
    // q4 holds a string-array draft value and is therefore restored as answered.
    expect(screen.getByText('1 of 4 answered · 3 unanswered')).toBeInTheDocument();
  });

  it('sanitises a bad draft payload on reload without crashing', async () => {
    window.localStorage.setItem(
      'brainbridge:assessment-draft:attempt-1',
      'not-json',
    );
    renderTake('/assessments/assessment-1?attempt=attempt-1');
    expect(await screen.findByText('Question 1 of 4')).toBeInTheDocument();
    expect(screen.getByText('0 of 4 answered · 4 unanswered')).toBeInTheDocument();
  });

  it('moves between questions, records every answer type and persists a draft', async () => {
    const user = userEvent.setup();
    renderTake('/assessments/assessment-1?attempt=attempt-1');
    await screen.findByText('Question 1 of 4');

    expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled();
    expect(screen.getByText('Not answered yet')).toBeInTheDocument();

    await user.click(screen.getByRole('radio', { name: 'Mutual exclusion' }));
    expect(screen.getByText('Answered')).toBeInTheDocument();
    expect(window.localStorage.getItem('brainbridge:assessment-draft:attempt-1')).toBe(
      JSON.stringify({ q1: 'Mutual exclusion' }),
    );

    await user.click(screen.getByRole('button', { name: 'Next' }));
    expect(screen.getByText('Question 2 of 4')).toBeInTheDocument();
    expect(screen.queryByRole('radio', { name: 'Mutual exclusion' })).not.toBeInTheDocument();

    await user.click(screen.getByRole('checkbox', { name: 'Mutual exclusion' }));
    await user.click(screen.getByRole('checkbox', { name: 'Hold and wait' }));
    await user.click(screen.getByRole('checkbox', { name: 'No preemption' }));
    await user.click(screen.getByRole('checkbox', { name: 'Hold and wait' }));
    await user.click(screen.getByRole('checkbox', { name: 'Hold and wait' }));
    expect(
      JSON.parse(
        window.localStorage.getItem('brainbridge:assessment-draft:attempt-1') ?? '{}',
      ),
    ).toEqual({
      q1: 'Mutual exclusion',
      q2: ['Mutual exclusion', 'No preemption', 'Hold and wait'],
    });

    await user.click(screen.getByRole('button', { name: 'Next' }));
    expect(screen.getByText('Question 3 of 4')).toBeInTheDocument();
    await user.click(screen.getByRole('radio', { name: 'False' }));

    await user.click(screen.getByRole('button', { name: 'Next' }));
    expect(screen.getByText('Question 4 of 4')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled();
    await user.type(screen.getByLabelText('Your answer'), '  Wait-for graph  ');
    expect(screen.getByText(/18\/4000 characters\./)).toBeInTheDocument();
    expect(screen.getByText('4 of 4 answered')).toBeInTheDocument();
    expect(screen.getByRole('progressbar', { name: 'Assessment progress' })).toHaveAttribute(
      'aria-valuenow',
      '4',
    );
    expect(screen.getByRole('progressbar', { name: 'Assessment progress' })).toHaveAttribute(
      'aria-valuemax',
      '4',
    );

    await user.click(screen.getByRole('button', { name: 'Previous' }));
    expect(screen.getByText('Question 3 of 4')).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'False' })).toBeChecked();
    expect(screen.getByRole('progressbar', { name: 'Assessment progress' })).toHaveAttribute(
      'aria-valuenow',
      '3',
    );
  });

  it('requires confirmation, allows cancelling and omits unanswered questions from the payload', async () => {
    const user = userEvent.setup();
    renderTake('/assessments/assessment-1?attempt=attempt-1');
    await screen.findByText('Question 1 of 4');

    await user.click(screen.getByRole('radio', { name: 'Paging' }));
    await user.click(screen.getByRole('button', { name: 'Next' }));
    await user.click(screen.getByRole('button', { name: 'Next' }));
    await user.click(screen.getByRole('radio', { name: 'True' }));

    await user.click(screen.getByRole('button', { name: 'Submit assessment' }));
    let dialog = screen.getByRole('dialog', { name: 'Submit this assessment?' });
    expect(within(dialog).getByText(/You answered 2 of 4 questions\. 2 questions will be marked unanswered\./)).toBeInTheDocument();
    expect(apiMocks.submitAssessmentAttempt).not.toHaveBeenCalled();

    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Submit assessment' }));
    dialog = screen.getByRole('dialog', { name: 'Submit this assessment?' });
    await user.keyboard('{Escape}');
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });

    // Answers are still retained after cancelling.
    expect(screen.getByRole('radio', { name: 'True' })).toBeChecked();

    await user.click(screen.getByRole('button', { name: 'Submit assessment' }));
    dialog = screen.getByRole('dialog', { name: 'Submit this assessment?' });
    await user.click(within(dialog).getByRole('button', { name: 'Confirm submit' }));

    await waitFor(() => {
      expect(apiMocks.submitAssessmentAttempt).toHaveBeenCalledTimes(1);
    });
    expect(apiMocks.submitAssessmentAttempt).toHaveBeenCalledWith(
      'test-token',
      'assessment-1',
      'attempt-1',
      {
        answers: [
          { question_id: 'q1', answer: 'Paging' },
          { question_id: 'q3', answer: 'True' },
        ],
      },
    );
    expect(await screen.findByText('Results destination: assessment-1 / attempt-1')).toBeInTheDocument();
    expect(window.localStorage.getItem('brainbridge:assessment-draft:attempt-1')).toBeNull();
  });

  it('keeps the dialog, answers and draft when submission fails, then retries', async () => {
    const user = userEvent.setup();
    apiMocks.submitAssessmentAttempt
      .mockRejectedValueOnce(
        new ApiError('Your session has expired. Sign in again.', {
          status: 401,
          code: 'not_authenticated',
        }),
      )
      .mockResolvedValueOnce(makeAttemptResult());

    renderTake('/assessments/assessment-1?attempt=attempt-1');
    await screen.findByText('Question 1 of 4');
    await user.click(screen.getByRole('radio', { name: 'Paging' }));
    await user.click(screen.getByRole('button', { name: 'Submit assessment' }));
    const dialog = screen.getByRole('dialog', { name: 'Submit this assessment?' });
    await user.click(within(dialog).getByRole('button', { name: 'Confirm submit' }));

    expect(await within(dialog).findByText('Your session has expired')).toBeInTheDocument();
    expect(
      within(dialog).getByText('Your session has expired. Sign in again to continue.'),
    ).toBeInTheDocument();
    expect(screen.getByRole('dialog', { name: 'Submit this assessment?' })).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'Paging' })).toBeChecked();
    expect(window.localStorage.getItem('brainbridge:assessment-draft:attempt-1')).toBe(
      JSON.stringify({ q1: 'Paging' }),
    );

    await user.click(
      within(screen.getByRole('dialog', { name: 'Submit this assessment?' })).getByRole(
        'button',
        { name: 'Confirm submit' },
      ),
    );
    expect(await screen.findByText('Results destination: assessment-1 / attempt-1')).toBeInTheDocument();
    expect(apiMocks.submitAssessmentAttempt).toHaveBeenCalledTimes(2);
  });

  it('redirects already submitted attempts to their results', async () => {
    apiMocks.getAssessmentAttempt.mockResolvedValue(
      makeAttemptTake({
        status: 'submitted',
        submitted_at: '2026-12-21T09:06:30Z',
      }),
    );

    renderTake('/assessments/assessment-1?attempt=attempt-1');
    expect(await screen.findByText('Results destination: assessment-1 / attempt-1')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Submit assessment' })).not.toBeInTheDocument();
  });

  it('shows a retryable error when the stored attempt fails to load', async () => {
    const user = userEvent.setup();
    apiMocks.getAssessmentAttempt
      .mockRejectedValueOnce(
        new ApiError('The attempt could not be loaded.', {
          status: 404,
          code: 'attempt_not_found',
        }),
      )
      .mockResolvedValueOnce(makeAttemptTake());

    renderTake('/assessments/assessment-1?attempt=attempt-1');

    expect(await screen.findByText("We couldn't load this attempt")).toBeInTheDocument();
    expect(screen.getByText('The attempt could not be loaded.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /back to assessments/i })).toHaveAttribute(
      'href',
      '/assessments',
    );

    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('Question 1 of 4')).toBeInTheDocument();
  });

  it('shows a retryable error when the assessment overview fails to load', async () => {
    const user = userEvent.setup();
    apiMocks.getAssessment
      .mockRejectedValueOnce(
        new ApiError('Assessment not found.', { status: 404, code: 'assessment_not_found' }),
      )
      .mockResolvedValueOnce(makeAssessmentDetail());

    renderTake('/assessments/assessment-1');

    expect(await screen.findByText("We couldn't load this assessment")).toBeInTheDocument();
    expect(screen.getByText('Assessment not found.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByRole('heading', { name: 'Operating Systems Check-in' })).toBeInTheDocument();
  });

  it('handles an assessment with no questions', async () => {
    apiMocks.getAssessment.mockResolvedValue(
      makeAssessmentDetail({ question_count: 0, questions: [] }),
    );
    apiMocks.startAssessmentAttempt.mockResolvedValue(
      makeAttemptTake({ total_questions: 0, questions: [] }),
    );
    const user = userEvent.setup();

    renderTake('/assessments/assessment-1');
    await screen.findByRole('heading', { name: 'Operating Systems Check-in' });
    await user.click(screen.getByRole('button', { name: 'Start assessment' }));

    expect(await screen.findByText('This assessment has no questions')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /back to assessments/i })).toHaveAttribute(
      'href',
      '/assessments',
    );
  });

  it('navigates directly to results when starting returns a submitted attempt', async () => {
    apiMocks.startAssessmentAttempt.mockResolvedValue(
      makeAttemptTake({ status: 'submitted', submitted_at: '2026-12-21T09:06:30Z' }),
    );
    const user = userEvent.setup();

    renderTake('/assessments/assessment-1');
    await screen.findByRole('heading', { name: 'Operating Systems Check-in' });
    await user.click(screen.getByRole('button', { name: 'Start assessment' }));

    expect(await screen.findByText('Results destination: assessment-1 / attempt-1')).toBeInTheDocument();
  });
});
