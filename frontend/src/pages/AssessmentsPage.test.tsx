import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter, Route, Routes, useParams } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ToastProvider } from '@/context/ToastContext';
import { AssessmentsPage } from '@/pages/AssessmentsPage';
import { ApiError } from '@/services/api';
import {
  makeAssessment,
  makeAssessmentDashboard,
  makeAssessmentDetail,
  makeAttemptHistory,
  makeAttemptHistoryItem,
  makeInsights,
} from '@/test/learningFixtures';

const apiMocks = vi.hoisted(() => ({
  getAssessmentDashboard: vi.fn(),
  listAssessments: vi.fn(),
  getLearningInsights: vi.fn(),
  generateAssessment: vi.fn(),
  listAttemptHistory: vi.fn(),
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

function renderPage(path = '/assessments') {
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
            <Route path="/assessments" element={<AssessmentsPage />} />
            <Route
              path="/assessments/:assessmentId"
              element={<RouteDestination />}
            />
          </Routes>
        </QueryClientProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

function RouteDestination() {
  const { assessmentId } = useParams<{ assessmentId: string }>();
  return <p>Assessment destination: {assessmentId}</p>;
}

beforeEach(() => {
  Object.values(apiMocks).forEach((mock) => mock.mockReset());
  apiMocks.getAssessmentDashboard.mockResolvedValue(makeAssessmentDashboard());
  apiMocks.listAssessments.mockResolvedValue({
    items: [makeAssessment()],
    total: 1,
    limit: 20,
    offset: 0,
  });
  apiMocks.getLearningInsights.mockResolvedValue(makeInsights());
  apiMocks.listAttemptHistory.mockResolvedValue(makeAttemptHistory([]));
  apiMocks.generateAssessment.mockResolvedValue(
    makeAssessmentDetail({ id: 'assessment-new' }),
  );
});

describe('AssessmentsPage', () => {
  it('loads the dashboard, shows honest stats, in-progress resume and topic evidence', async () => {
    let resolveDashboard!: (
      value: ReturnType<typeof makeAssessmentDashboard>,
    ) => void;
    const dashboardPromise = new Promise<ReturnType<typeof makeAssessmentDashboard>>(
      (resolve) => {
        resolveDashboard = resolve;
      },
    );
    apiMocks.getAssessmentDashboard.mockReturnValue(dashboardPromise);

    renderPage();

    expect(screen.getByText(/loading your assessments/i)).toBeInTheDocument();

    resolveDashboard(
      makeAssessmentDashboard({
        recommended_topics: ['Deadlock', 'Memory Management'],
        in_progress_attempts: [
          makeAttemptHistoryItem({
            attempt_id: 'attempt-ip',
            assessment_id: 'assessment-1',
            assessment_title: 'Algebra Check-in',
            status: 'in_progress',
            submitted_at: null,
            percentage: null,
            completion_time_seconds: null,
          }),
        ],
      }),
    );

    expect(
      await screen.findByRole('heading', { name: 'Weekly Assessments' }),
    ).toBeInTheDocument();

    expect(screen.getAllByText('72.50%').length).toBeGreaterThan(0);
    expect(screen.getAllByText('80%').length).toBeGreaterThan(0);
    expect(screen.getByText('Continue where you left off')).toBeInTheDocument();
    const resumeLink = screen.getByRole('link', {
      name: 'Resume in-progress attempt for Algebra Check-in',
    });
    expect(resumeLink).toHaveAttribute(
      'href',
      '/assessments/assessment-1?attempt=attempt-ip',
    );

    const recommended = screen.getByLabelText('Recommended topics');
    expect(within(recommended).getByText('Deadlock')).toBeInTheDocument();

    const available = await screen.findByRole('list', {
      name: 'Available assessments',
    });
    expect(
      within(available).getByText('Operating Systems Check-in'),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('link', {
        name: 'Open assessment Operating Systems Check-in',
      }),
    ).toHaveAttribute('href', '/assessments/assessment-1');

    const topicList = await screen.findByRole('list', {
      name: 'Topic performance',
    });
    expect(within(topicList).getByText('Operating Systems')).toBeInTheDocument();
    expect(within(topicList).getByText('Deadlock')).toBeInTheDocument();
    expect(
      screen.getByRole('progressbar', { name: 'Operating Systems accuracy' }),
    ).toHaveAttribute('aria-valuenow', '83');

    expect(
      await screen.findByText('No attempts yet'),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Topic-level performance requires graded answers/i),
    ).toBeInTheDocument();
  });

  it('prefills a recommended topic from the query string and submits the validated payload', async () => {
    const user = userEvent.setup();
    apiMocks.listAssessments.mockResolvedValue({
      items: [],
      total: 0,
      limit: 20,
      offset: 0,
    });

    renderPage('/assessments?topic=Deadlock');

    await screen.findByRole('heading', { name: 'Weekly Assessments' });
    const selected = screen.getByRole('list', { name: 'Selected topics' });
    expect(within(selected).getByText('Deadlock')).toBeInTheDocument();

    await user.type(screen.getByLabelText('Title (optional)'), 'Deadlock Review');
    await user.type(screen.getByLabelText('Programme (optional)'), 'CSE');
    await user.type(screen.getByLabelText('Add a topic'), 'Algebra');
    await user.click(screen.getByRole('button', { name: 'Add topic' }));
    await user.selectOptions(
      screen.getByLabelText('Study document (optional)'),
      'doc-1',
    );
    await user.selectOptions(screen.getByLabelText('Content language'), 'ta');
    await user.selectOptions(screen.getByLabelText('Difficulty'), 'hard');
    const countInput = screen.getByLabelText('Number of questions');
    await user.clear(countInput);
    await user.type(countInput, '3');
    await user.click(screen.getByLabelText('True / False'));
    await user.click(screen.getByLabelText('Short answer'));
    await user.type(
      screen.getByLabelText('Or paste study material (optional)'),
      'Key notes',
    );

    await user.click(screen.getByRole('button', { name: 'Generate assessment' }));

    await waitFor(() => {
      expect(apiMocks.generateAssessment).toHaveBeenCalledTimes(1);
    });
    expect(apiMocks.generateAssessment).toHaveBeenCalledWith('test-token', {
      topics: ['Deadlock', 'Algebra'],
      difficulty: 'hard',
      question_count: 3,
      question_types: ['mcq', 'multiple_select'],
      language: 'ta',
      title: 'Deadlock Review',
      programme: 'CSE',
      document_id: 'doc-1',
      study_material: 'Key notes',
    });
    expect(
      await screen.findByText('Assessment destination: assessment-new'),
    ).toBeInTheDocument();
  });

  it('validates the generator form before calling the API', async () => {
    const user = userEvent.setup();
    apiMocks.getAssessmentDashboard.mockResolvedValue(
      makeAssessmentDashboard({
        ready_documents: [],
        recommended_topics: [],
      }),
    );
    apiMocks.listAssessments.mockResolvedValue({
      items: [],
      total: 0,
      limit: 20,
      offset: 0,
    });

    renderPage();

    await screen.findByRole('heading', { name: 'Weekly Assessments' });
    await user.click(screen.getByRole('button', { name: 'Generate assessment' }));
    expect(
      screen.getByRole('alert'),
    ).toHaveTextContent('Add at least one topic or select a study document.');

    await user.type(screen.getByLabelText('Add a topic'), 'Algebra');
    await user.click(screen.getByRole('button', { name: 'Add topic' }));
    const countInput = screen.getByLabelText('Number of questions');
    await user.clear(countInput);
    await user.type(countInput, '0');
    await user.click(screen.getByRole('button', { name: 'Generate assessment' }));
    expect(screen.getByRole('alert')).toHaveTextContent(
      'Question count must be a whole number from 1 to 15.',
    );

    await user.clear(countInput);
    await user.type(countInput, '3');
    for (const label of [
      'Multiple choice',
      'Multiple select',
      'True / False',
      'Short answer',
    ]) {
      await user.click(screen.getByLabelText(label));
    }
    await user.click(screen.getByRole('button', { name: 'Generate assessment' }));
    expect(screen.getByRole('alert')).toHaveTextContent(
      'Select at least one question type.',
    );
    expect(apiMocks.generateAssessment).not.toHaveBeenCalled();
    expect(screen.getByText('No assessments yet')).toBeInTheDocument();
  });

  it('shows the unavailable-AI state while keeping existing assessments usable', async () => {
    apiMocks.getAssessmentDashboard.mockResolvedValue(
      makeAssessmentDashboard({
        can_generate: false,
        ai_configured: false,
      }),
    );
    apiMocks.listAttemptHistory.mockResolvedValue(
      makeAttemptHistory([makeAttemptHistoryItem()]),
    );

    renderPage();

    expect(
      await screen.findByText('AI assessment generation is unavailable'),
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Generate assessment' })).toBeDisabled();
    const available = await screen.findByRole('list', {
      name: 'Available assessments',
    });
    expect(
      within(available).getByText('Operating Systems Check-in'),
    ).toBeInTheDocument();
  });

  it('filters and paginates real attempt history', async () => {
    const user = userEvent.setup();

    apiMocks.listAssessments.mockResolvedValue({
      items: [],
      total: 0,
      limit: 20,
      offset: 0,
    });
    apiMocks.listAttemptHistory.mockImplementation(
      (
        _token: string,
        params: {
          status?: string;
          offset?: number;
          limit?: number;
        },
      ) => {
        if (params.status === 'submitted' && params.offset === 10) {
          return Promise.resolve(
            makeAttemptHistory(
              [
                makeAttemptHistoryItem({
                  attempt_id: 'attempt-page-2',
                  assessment_title: 'Second Page Quiz',
                }),
              ],
              { total: 25, limit: 10, offset: 10 },
            ),
          );
        }
        if (params.status === 'submitted') {
          return Promise.resolve(
            makeAttemptHistory(
              [
                makeAttemptHistoryItem({
                  attempt_id: 'attempt-sub',
                  assessment_title: 'Submitted Algebra Quiz',
                }),
              ],
              { total: 25, limit: 10, offset: 0 },
            ),
          );
        }
        return Promise.resolve(
          makeAttemptHistory(
            [
              makeAttemptHistoryItem({
                attempt_id: 'attempt-ip',
                assessment_title: 'Ongoing Quiz',
                status: 'in_progress',
                submitted_at: null,
                percentage: null,
                completion_time_seconds: null,
              }),
            ],
            { total: 25, limit: 10, offset: 0 },
          ),
        );
      },
    );

    renderPage();

    const historyList = await screen.findByRole('list', {
      name: 'Assessment attempts',
    });
    expect(within(historyList).getByText('Ongoing Quiz')).toBeInTheDocument();
    expect(
      within(historyList).getByRole('link', {
        name: 'Resume attempt for Ongoing Quiz',
      }),
    ).toHaveAttribute(
      'href',
      '/assessments/assessment-1?attempt=attempt-ip',
    );

    await user.selectOptions(screen.getByLabelText('Filter by status'), 'submitted');

    expect(
      await screen.findByText('Submitted Algebra Quiz'),
    ).toBeInTheDocument();
    expect(apiMocks.listAttemptHistory).toHaveBeenCalledWith(
      'test-token',
      expect.objectContaining({ status: 'submitted', limit: 10, offset: 0 }),
      expect.anything(),
    );
    expect(screen.getByText('Page 1 of 3')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Next page' }));

    expect(await screen.findByText('Second Page Quiz')).toBeInTheDocument();
    expect(apiMocks.listAttemptHistory).toHaveBeenCalledWith(
      'test-token',
      expect.objectContaining({ status: 'submitted', limit: 10, offset: 10 }),
      expect.anything(),
    );
    expect(screen.getByText('Page 2 of 3')).toBeInTheDocument();
    expect(
      screen.getByRole('link', {
        name: 'View results for Second Page Quiz',
      }),
    ).toHaveAttribute(
      'href',
      '/assessments/assessment-1/results/attempt-page-2',
    );
  });

  it('shows a retryable error when the dashboard request fails', async () => {
    const user = userEvent.setup();
    apiMocks.getAssessmentDashboard.mockRejectedValueOnce(
      new ApiError('Too many requests right now.', {
        status: 429,
        code: 'rate_limited',
      }),
    );

    renderPage();

    expect(
      await screen.findByText('Too many requests'),
    ).toBeInTheDocument();
    expect(screen.getByText('Too many requests right now.')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Try again' }));

    expect(
      await screen.findByRole('heading', { name: 'Weekly Assessments' }),
    ).toBeInTheDocument();
  });

  it('shows and recovers from a history loading error', async () => {
    const user = userEvent.setup();
    apiMocks.getAssessmentDashboard.mockResolvedValue(
      makeAssessmentDashboard(),
    );
    apiMocks.listAttemptHistory
      .mockRejectedValueOnce(
        new ApiError('History service is unavailable.', {
          status: 429,
          code: 'rate_limited',
        }),
      )
      .mockResolvedValue(makeAttemptHistory([]));

    renderPage();

    expect(await screen.findByText('Too many requests')).toBeInTheDocument();
    expect(
      screen.getByText('History service is unavailable.'),
    ).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Try again' }));

    expect(await screen.findByText('No attempts yet')).toBeInTheDocument();
  });
});
