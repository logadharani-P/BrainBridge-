import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ToastProvider } from '@/context/ToastContext';
import { AssessmentResultsPage } from '@/pages/AssessmentResultsPage';
import { ApiError } from '@/services/api';
import {
  makeAnswerReview,
  makeAttemptResult,
  makeAttemptReward,
  makeTopicPerformance,
} from '@/test/learningFixtures';

const apiMocks = vi.hoisted(() => ({
  getAttemptResults: vi.fn(),
  explainMistake: vi.fn(),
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

function renderResults(
  path = '/assessments/assessment-1/results/attempt-1',
  withRoute = true,
) {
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
          {withRoute ? (
            <Routes>
              <Route
                path="/assessments/:assessmentId/results/:attemptId"
                element={<AssessmentResultsPage />}
              />
              <Route path="*" element={<p>Other route</p>} />
            </Routes>
          ) : (
            <AssessmentResultsPage />
          )}
        </QueryClientProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  Object.values(apiMocks).forEach((mock) => mock.mockReset());
  apiMocks.getAttemptResults.mockResolvedValue(makeAttemptResult());
  apiMocks.explainMistake.mockResolvedValue({
    question_id: 'q3',
    explanation:
      'Memory has no effect on deadlock because all four Coffman conditions would still hold.',
    next_step: 'Review the four Coffman conditions and why each one must be broken.',
    grounded_in_source: true,
  });
});

describe('AssessmentResultsPage', () => {
  it('shows a loader while results are being fetched', async () => {
    let resolveResults!: (value: ReturnType<typeof makeAttemptResult>) => void;
    apiMocks.getAttemptResults.mockReturnValue(
      new Promise((resolve) => {
        resolveResults = resolve;
      }),
    );

    renderResults();
    expect(screen.getByText('Loading your results…')).toBeInTheDocument();

    resolveResults(makeAttemptResult());
    expect(
      await screen.findByRole('heading', { name: 'Operating Systems Check-in' }),
    ).toBeInTheDocument();
    expect(screen.queryByText('Loading your results…')).not.toBeInTheDocument();
  });

  it('renders the real persisted score, counts, time, rewards, topics and answer review', async () => {
    renderResults();

    expect(
      await screen.findByRole('heading', { name: 'Operating Systems Check-in' }),
    ).toBeInTheDocument();
    const header = screen
      .getByRole('heading', { name: 'Operating Systems Check-in' })
      .closest('.surface-card') as HTMLElement;
    expect(header).not.toBeNull();
    expect(screen.getByText('Submitted')).toBeInTheDocument();
    expect(screen.getByText('From study document')).toBeInTheDocument();
    expect(screen.getByText('Topics: Operating Systems, Deadlock')).toBeInTheDocument();
    expect(within(header).getByText('Overall score')).toBeInTheDocument();
    expect(within(header).getByText('75%')).toBeInTheDocument();
    expect(within(header).getByText('3 / 4 points scored')).toBeInTheDocument();
    expect(within(header).getByText(/Completed in 6m 30s/)).toBeInTheDocument();

    // The score card separates correct, incorrect, unanswered and time.
    expect(within(header).getByText('Correct').closest('div')).toHaveTextContent('3');
    expect(within(header).getByText('Incorrect').closest('div')).toHaveTextContent('1');
    expect(within(header).getByText('Unanswered').closest('div')).toHaveTextContent('0');
    expect(within(header).getByText('Time taken')).toBeInTheDocument();
    expect(within(header).getAllByText('6m 30s').length).toBeGreaterThan(0);

    expect(screen.getByText('Rewards from this attempt')).toBeInTheDocument();
    expect(screen.getByText('+75 XP')).toBeInTheDocument();
    expect(screen.getByText('Total XP: 145 · Level 2: Focused Learner')).toBeInTheDocument();
    expect(screen.getByText('Level up from level 1 to level 2!')).toBeInTheDocument();
    expect(
      screen.getByRole('link', { name: /view xp & badges/i }),
    ).toHaveAttribute('href', '/gamification');
    const newAchievements = screen.getByRole('list', { name: 'New achievements' });
    expect(within(newAchievements).getByText('First Assessment')).toBeInTheDocument();

    expect(screen.getByText('Topic performance')).toBeInTheDocument();
    expect(screen.getByRole('progressbar', { name: 'Operating Systems accuracy' })).toHaveAttribute(
      'aria-valuenow',
      '75',
    );
    expect(screen.getByText('3 correct · 1 incorrect')).toBeInTheDocument();

    expect(screen.getByRole('heading', { name: 'Answer review' })).toBeInTheDocument();
    const review1 = screen.getByRole('article', { name: 'Question 1 review' });
    expect(within(review1).getByText('Which of these is a necessary condition for deadlock?')).toBeInTheDocument();
    expect(within(review1).getAllByText('Mutual exclusion').length).toBe(2);
    expect(within(review1).getByText('Source: Page 12')).toBeInTheDocument();
    expect(within(review1).getByText(/Operating Systems Notes\.pdf/)).toBeInTheDocument();
    expect(
      within(review1).getByText(/Deadlock requires mutual exclusion, hold and wait/),
    ).toBeInTheDocument();
    expect(within(review1).getByText(/Auto-graded/)).toBeInTheDocument();
    expect(within(review1).getByText('Correct')).toBeInTheDocument();

    const review2 = screen.getByRole('article', { name: 'Question 2 review' });
    expect(within(review2).getByText('Multiple select')).toBeInTheDocument();
    expect(within(review2).getAllByText('Mutual exclusion, Hold and wait, No preemption').length).toBeGreaterThan(0);

    const review3 = screen.getByRole('article', { name: 'Question 3 review' });
    expect(within(review3).getByText('Incorrect')).toBeInTheDocument();
    expect(within(review3).getByText('Your answer').closest('div')).toHaveTextContent('True');
    expect(within(review3).getByText('Correct answer').closest('div')).toHaveTextContent('False');
    expect(
      within(review3).getByRole('button', { name: 'Explain my mistake for question 3' }),
    ).toBeEnabled();

    const review4 = screen.getByRole('article', { name: 'Question 4 review' });
    expect(within(review4).getByText('Short answer')).toBeInTheDocument();
    // Correct answers do not offer mistake explanations.
    expect(
      within(review4).queryByRole('button', { name: /explain my mistake/i }),
    ).not.toBeInTheDocument();
  });

  it('shows a provisional score when answers need review and marks them clearly', async () => {
    apiMocks.getAttemptResults.mockResolvedValue(
      makeAttemptResult({
        percentage: null,
        needs_review_count: 1,
        correct_count: 2,
        incorrect_count: 1,
        answered_count: 4,
        score_points: 2,
        max_points: 4,
        answers: [
          makeAnswerReview(),
          makeAnswerReview({ question_id: 'q2', position: 2 }),
          makeAnswerReview({
            question_id: 'q3',
            position: 3,
            question_type: 'short_answer',
            prompt: 'Explain why adding memory does not prevent deadlock.',
            submitted_answer: 'Because deadlock depends on circular wait.',
            grading_status: 'needs_review',
            is_correct: null,
            awarded_points: 0,
            grading_method: 'review',
            correct_answer: 'Deadlock requires all four Coffman conditions to hold.',
            explanation: 'All four Coffman conditions must hold simultaneously.',
            feedback: 'The response could not be graded reliably.',
          }),
        ],
      }),
    );

    renderResults();

    expect(
      await screen.findByRole('heading', { name: 'Operating Systems Check-in' }),
    ).toBeInTheDocument();
    expect(screen.getByText('Provisional score')).toBeInTheDocument();
    expect(screen.getByText('Pending review')).toBeInTheDocument();
    expect(screen.getByText('2 / 4 points scored')).toBeInTheDocument();
    expect(
      screen.getByText(/1 answer needs review, so an overall percentage is not shown yet/),
    ).toBeInTheDocument();
    expect(screen.getByText('1 need review')).toBeInTheDocument();

    const review3 = screen.getByRole('article', { name: 'Question 3 review' });
    expect(within(review3).getByText('Needs review')).toBeInTheDocument();
    expect(
      within(review3).getByText(/could not be graded reliably, so it was not counted as correct or incorrect/i),
    ).toBeInTheDocument();
    expect(
      within(review3).queryByRole('button', { name: /explain my mistake/i }),
    ).not.toBeInTheDocument();
  });

  it('explains a mistake through the API and handles errors without inventing an answer', async () => {
    const user = userEvent.setup();
    renderResults();

    const review3 = await screen.findByRole('article', { name: 'Question 3 review' });
    await user.click(
      within(review3).getByRole('button', { name: 'Explain my mistake for question 3' }),
    );

    await waitFor(() => {
      expect(apiMocks.explainMistake).toHaveBeenCalledWith(
        'test-token',
        'assessment-1',
        'attempt-1',
        'q3',
      );
    });
    expect(
      await within(review3).findByText(/Memory has no effect on deadlock because all four Coffman conditions/),
    ).toBeInTheDocument();
    expect(within(review3).getByText(/Next step:/)).toBeInTheDocument();
    expect(
      within(review3).getByText(/Grounded in the stored question, answer key, and study-material excerpt/),
    ).toBeInTheDocument();
    expect(
      within(review3).queryByRole('button', { name: /explain my mistake/i }),
    ).not.toBeInTheDocument();
    expect(apiMocks.explainMistake).toHaveBeenCalledTimes(1);
  });

  it('shows an inline error when the mistake explanation fails and can retry', async () => {
    const user = userEvent.setup();
    apiMocks.explainMistake
      .mockRejectedValueOnce(
        new ApiError('AI provider is not configured on the server.', {
          status: 503,
          code: 'ai_provider_unavailable',
        }),
      )
      .mockResolvedValueOnce({
        question_id: 'q3',
        explanation: 'Grounded explanation after retry.',
        next_step: 'Review the Coffman conditions.',
        grounded_in_source: false,
      });

    renderResults();
    const review3 = await screen.findByRole('article', { name: 'Question 3 review' });
    await user.click(
      within(review3).getByRole('button', { name: 'Explain my mistake for question 3' }),
    );

    expect(
      await within(review3).findByText('AI provider is not configured on the server.'),
    ).toBeInTheDocument();
    expect(
      within(review3).getByRole('button', { name: 'Explain my mistake for question 3' }),
    ).toBeEnabled();

    await user.click(
      within(review3).getByRole('button', { name: 'Explain my mistake for question 3' }),
    );
    expect(
      await within(review3).findByText('Grounded explanation after retry.'),
    ).toBeInTheDocument();
    expect(
      within(review3).getByText(/Grounded in the stored question, answer key, and explanation/),
    ).toBeInTheDocument();
  });

  it('shows a loading state on the explanation button while the request is pending', async () => {
    const user = userEvent.setup();
    let resolveExplain!: (value: {
      question_id: string;
      explanation: string;
      next_step: string;
      grounded_in_source: boolean;
    }) => void;
    apiMocks.explainMistake.mockReturnValue(
      new Promise((resolve) => {
        resolveExplain = resolve;
      }),
    );

    renderResults();
    const review3 = await screen.findByRole('article', { name: 'Question 3 review' });
    await user.click(
      within(review3).getByRole('button', { name: 'Explain my mistake for question 3' }),
    );

    expect(within(review3).getByRole('button', { name: /explain my mistake/i })).toBeDisabled();
    expect(screen.getByRole('status')).toHaveTextContent('Asking AI for a grounded explanation…');

    resolveExplain({
      question_id: 'q3',
      explanation: 'Explanation text.',
      next_step: 'Next step text.',
      grounded_in_source: true,
    });
    expect(await within(review3).findByText('Explanation text.')).toBeInTheDocument();
    expect(screen.queryByText('Asking AI for a grounded explanation…')).not.toBeInTheDocument();
  });

  it('shows honest states when topic evidence or answer records are missing', async () => {
    apiMocks.getAttemptResults.mockResolvedValue(
      makeAttemptResult({
        topic_performance: [
          makeTopicPerformance({
            topic: 'Deadlock',
            graded: 2,
            accuracy: 0.5,
            correct: 1,
            incorrect: 1,
            total_questions: 2,
            answered: 2,
          }),
        ],
        answers: [],
        gamification: makeAttemptReward({ new_achievements: [], leveled_up: false }),
      }),
    );

    renderResults();

    expect(
      await screen.findByRole('heading', { name: 'Operating Systems Check-in' }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole('progressbar', { name: 'Deadlock accuracy' }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByText(/2 graded answers — not enough to visualise accuracy for this topic yet/),
    ).toBeInTheDocument();
    expect(screen.getByText(/No new achievements unlocked on this attempt/)).toBeInTheDocument();
    expect(screen.queryByText(/Level up from level/)).not.toBeInTheDocument();
    expect(screen.getByText('No answer records')).toBeInTheDocument();
  });

  it('shows an empty state when topic labels are absent', async () => {
    apiMocks.getAttemptResults.mockResolvedValue(
      makeAttemptResult({ topic_performance: [], answers: [] }),
    );
    renderResults();

    expect(await screen.findByText('No topic breakdown for this attempt')).toBeInTheDocument();
    expect(screen.getByText(/Questions in this attempt had no topic labels/)).toBeInTheDocument();
  });

  it('retries loading results after a failure', async () => {
    const user = userEvent.setup();
    apiMocks.getAttemptResults
      .mockRejectedValueOnce(
        new ApiError('Results are not ready yet.', {
          status: 404,
          code: 'attempt_results_not_ready',
        }),
      )
      .mockResolvedValueOnce(makeAttemptResult());

    renderResults();

    expect(await screen.findByText("We couldn't load these results")).toBeInTheDocument();
    expect(screen.getByText('Results are not ready yet.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /back to assessments/i })).toHaveAttribute(
      'href',
      '/assessments',
    );

    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(
      await screen.findByRole('heading', { name: 'Operating Systems Check-in' }),
    ).toBeInTheDocument();
  });

  it('refreshes the results from the server and links back to the assessment', async () => {
    const user = userEvent.setup();
    apiMocks.getAttemptResults
      .mockResolvedValueOnce(makeAttemptResult())
      .mockResolvedValueOnce(
        makeAttemptResult({
          percentage: 80,
          correct_count: 4,
          incorrect_count: 0,
        }),
      );

    renderResults();
    await screen.findByRole('heading', { name: 'Operating Systems Check-in' });
    expect(screen.getByRole('link', { name: 'Open assessment' })).toHaveAttribute(
      'href',
      '/assessments/assessment-1',
    );

    await user.click(screen.getByRole('button', { name: 'Refresh results' }));

    expect(await screen.findByText('80%')).toBeInTheDocument();
    expect(apiMocks.getAttemptResults).toHaveBeenCalledTimes(2);
  });

  it('shows an error when the link is missing identifiers', () => {
    renderResults('/not-a-results-route', false);
    expect(screen.getByText('Results not found')).toBeInTheDocument();
    expect(
      screen.getByText('This results link is missing an assessment or attempt identifier.'),
    ).toBeInTheDocument();
  });
});
