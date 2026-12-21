import { render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ThemeProvider } from '@/context/ThemeContext';
import { ToastProvider } from '@/context/ToastContext';
import { AppRoutes } from '@/routes/AppRoutes';
import {
  makeAssessmentDashboard,
  makeAssessmentDetail,
  makeAttemptResult,
  makeAttemptTake,
  makeDashboardResponse,
  makeGamificationDashboard,
  makeInsights,
  makeProfile,
  makeStudyPlanResponse,
} from '@/test/learningFixtures';

const apiMocks = vi.hoisted(() => ({
  getDashboard: vi.fn(),
  getProfile: vi.fn(),
  getAssessmentDashboard: vi.fn(),
  listAssessments: vi.fn(),
  getAssessment: vi.fn(),
  startAssessmentAttempt: vi.fn(),
  getAssessmentAttempt: vi.fn(),
  getAttemptResults: vi.fn(),
  getGamificationDashboard: vi.fn(),
  listXpHistory: vi.fn(),
  listLearningActivity: vi.fn(),
  getLearningInsights: vi.fn(),
  getStudyPlan: vi.fn(),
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
    session: { access_token: 'test-token', user: { id: 'user-1', email: 'meera@example.edu' } },
    userId: 'user-1',
    userEmail: 'meera@example.edu',
    signIn: vi.fn(),
    signUp: vi.fn(),
    signOut: vi.fn(),
    requestPasswordReset: vi.fn(),
    updatePassword: vi.fn(),
  }),
}));

vi.mock('@/hooks/useProfile', () => ({
  useProfile: () => ({
    data: makeProfile(),
    isLoading: false,
    isError: false,
    error: null,
    refetch: vi.fn(),
  }),
}));

function renderAt(path: string) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, retryDelay: 0, gcTime: Infinity },
      mutations: { retry: false },
    },
  });
  return render(
    <MemoryRouter initialEntries={[path]}>
      <ThemeProvider>
        <ToastProvider>
          <QueryClientProvider client={queryClient}>
            <AppRoutes />
          </QueryClientProvider>
        </ToastProvider>
      </ThemeProvider>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  Object.values(apiMocks).forEach((mock) => mock.mockReset());
  apiMocks.getDashboard.mockResolvedValue(makeDashboardResponse());
  apiMocks.getAssessmentDashboard.mockResolvedValue(makeAssessmentDashboard());
  apiMocks.listAssessments.mockResolvedValue({
    items: [],
    total: 0,
    limit: 20,
    offset: 0,
  });
  apiMocks.getAssessment.mockResolvedValue(makeAssessmentDetail());
  apiMocks.startAssessmentAttempt.mockResolvedValue(makeAttemptTake());
  apiMocks.getAssessmentAttempt.mockResolvedValue(makeAttemptTake());
  apiMocks.getAttemptResults.mockResolvedValue(makeAttemptResult());
  apiMocks.getGamificationDashboard.mockResolvedValue(makeGamificationDashboard());
  apiMocks.listXpHistory.mockResolvedValue({
    items: [],
    total: 0,
    limit: 10,
    offset: 0,
  });
  apiMocks.listLearningActivity.mockResolvedValue({
    items: [],
    total: 0,
    limit: 10,
    offset: 0,
  });
  apiMocks.getLearningInsights.mockResolvedValue(makeInsights());
  apiMocks.getStudyPlan.mockResolvedValue(makeStudyPlanResponse());
});

describe('learning routes inside the authenticated app shell', () => {
  it.each([
    ['/assessments', 'Weekly Assessments', 'assessments'],
    ['/gamification', 'Gamified Learning', 'gamification'],
    ['/study-plan', 'Study Plan', 'study-plan'],
  ])('renders %s with the real page inside the app layout', async (path, heading) => {
    renderAt(path);

    expect(await screen.findByRole('heading', { name: heading })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Switch to dark theme' })).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: 'Weekly Assessments' }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole('link', { name: 'Gamified Learning' }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole('link', { name: 'Study Plan' }).length).toBeGreaterThan(0);
  });

  it('renders the assessment taking route', async () => {
    renderAt('/assessments/assessment-1?attempt=attempt-1');

    expect(
      await screen.findByRole('heading', { name: 'Operating Systems Check-in' }),
    ).toBeInTheDocument();
    expect(apiMocks.getAssessmentAttempt).toHaveBeenCalledWith(
      'test-token',
      'assessment-1',
      'attempt-1',
      expect.anything(),
    );
  });

  it('renders the assessment overview/start route', async () => {
    renderAt('/assessments/assessment-1');

    expect(
      await screen.findByRole('heading', { name: 'Operating Systems Check-in' }),
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Start assessment' })).toBeInTheDocument();
  });

  it('renders the assessment results route', async () => {
    renderAt('/assessments/assessment-1/results/attempt-1');

    expect(
      await screen.findByRole('heading', { name: 'Operating Systems Check-in' }),
    ).toBeInTheDocument();
    expect(apiMocks.getAttemptResults).toHaveBeenCalledWith(
      'test-token',
      'assessment-1',
      'attempt-1',
      expect.anything(),
    );
    expect(screen.getByRole('heading', { name: 'Answer review' })).toBeInTheDocument();
  });
});
