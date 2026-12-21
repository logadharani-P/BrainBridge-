import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ToastProvider } from '@/context/ToastContext';
import { GamificationPage } from '@/pages/GamificationPage';
import { ApiError } from '@/services/api';
import {
  makeAchievement,
  makeActivityList,
  makeGamificationDashboard,
  makeGamificationSummary,
  makeLearningActivity,
  makeLevelInfo,
  makeXpHistory,
  makeXpTransaction,
} from '@/test/learningFixtures';

const apiMocks = vi.hoisted(() => ({
  getGamificationDashboard: vi.fn(),
  listXpHistory: vi.fn(),
  listLearningActivity: vi.fn(),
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

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, retryDelay: 0, gcTime: Infinity },
      mutations: { retry: false },
    },
  });
  return render(
    <MemoryRouter initialEntries={['/gamification']}>
      <ToastProvider>
        <QueryClientProvider client={queryClient}>
          <GamificationPage />
        </QueryClientProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  Object.values(apiMocks).forEach((mock) => mock.mockReset());
  apiMocks.getGamificationDashboard.mockResolvedValue(makeGamificationDashboard());
  apiMocks.listXpHistory.mockResolvedValue(makeXpHistory([makeXpTransaction()]));
  apiMocks.listLearningActivity.mockResolvedValue(
    makeActivityList([makeLearningActivity()]),
  );
});

describe('GamificationPage', () => {
  it('shows a loader while the gamification dashboard is loading', async () => {
    let resolveDashboard!: (
      value: ReturnType<typeof makeGamificationDashboard>,
    ) => void;
    apiMocks.getGamificationDashboard.mockReturnValue(
      new Promise((resolve) => {
        resolveDashboard = resolve;
      }),
    );

    renderPage();
    expect(screen.getByText('Loading your XP, streaks and badges…')).toBeInTheDocument();

    resolveDashboard(makeGamificationDashboard());
    expect(
      await screen.findByRole('heading', { name: 'Gamified Learning' }),
    ).toBeInTheDocument();
    expect(screen.queryByText('Loading your XP, streaks and badges…')).not.toBeInTheDocument();
  });

  it('renders only server-returned XP, levels, streaks, badges, rules and ledger entries', async () => {
    renderPage();

    expect(
      await screen.findByRole('heading', { name: 'Gamified Learning' }),
    ).toBeInTheDocument();
    expect(screen.queryByText('No verified learning activity yet')).not.toBeInTheDocument();

    // Total XP and level.
    expect(screen.getByText('Total XP')).toBeInTheDocument();
    expect(screen.getByText('145 XP')).toBeInTheDocument();
    expect(screen.getByText('Level 2: Focused Learner')).toBeInTheDocument();
    const levelBar = screen.getByRole('progressbar', { name: 'Progress to next level' });
    expect(levelBar).toHaveAttribute('aria-valuenow', '30');
    expect(levelBar).toHaveAttribute('aria-valuetext', '30% toward level 3');
    expect(screen.getByText('45 XP earned in this level · 105 XP to level 3')).toBeInTheDocument();

    // Streaks.
    expect(screen.getByText('Current streak')).toBeInTheDocument();
    expect(screen.getByText('3 days')).toBeInTheDocument();
    expect(screen.getByText('Best streak: 5 days')).toBeInTheDocument();
    expect(screen.getByText('Active today')).toBeInTheDocument();
    expect(screen.getByText(/Last verified activity: .*\(UTC\)\./)).toBeInTheDocument();

    // Badge count and accuracy stats.
    expect(screen.getByText('Badges earned')).toBeInTheDocument();
    expect(screen.getByText('1 / 3')).toBeInTheDocument();
    expect(screen.getByRole('progressbar', { name: 'Badges earned' })).toHaveAttribute(
      'aria-valuenow',
      '33',
    );
    expect(screen.getByText('Learning accuracy')).toBeInTheDocument();
    expect(screen.getByText('75%')).toBeInTheDocument();
    expect(screen.getByText(/2 assessments\s+completed/)).toBeInTheDocument();
    expect(screen.getByText('6 of 8 answered questions graded correct.')).toBeInTheDocument();
    expect(
      screen.getByText(
        'Streaks use UTC calendar days. Multiple verified activities on the same day count once.',
      ),
    ).toBeInTheDocument();

    // Earned vs locked badges.
    expect(screen.getByText('Earned badges (1)')).toBeInTheDocument();
    const earnedList = screen.getByRole('list', { name: 'Earned badges' });
    expect(
      within(earnedList).getByRole('article', { name: 'First Assessment: earned' }),
    ).toBeInTheDocument();
    expect(within(earnedList).getByText('Earned')).toBeInTheDocument();
    expect(within(earnedList).getByText(/Unlocked /)).toBeInTheDocument();

    expect(screen.getByText('Locked badges (2)')).toBeInTheDocument();
    const lockedList = screen.getByRole('list', { name: 'Locked badges' });
    expect(
      within(lockedList).getByRole('article', { name: 'Five Assessments Completed: locked' }),
    ).toBeInTheDocument();
    expect(
      within(lockedList).getByRole('article', { name: 'Topic Mastery: locked' }),
    ).toBeInTheDocument();
    expect(
      within(lockedList).getByRole('progressbar', { name: 'Five Assessments Completed progress' }),
    ).toHaveAttribute('aria-valuenow', '40');
    expect(within(lockedList).getByText('2 / 5')).toBeInTheDocument();
    expect(
      within(lockedList).getByRole('progressbar', { name: 'Topic Mastery progress' }),
    ).toHaveAttribute('aria-valuenow', '0');
    expect(within(lockedList).getByText('0 / 1')).toBeInTheDocument();

    // XP rules from the API.
    const rules = screen.getByRole('list', { name: 'XP rules' });
    expect(within(rules).getByText('Complete and submit an assessment')).toBeInTheDocument();
    expect(within(rules).getByText('Each correctly answered question')).toBeInTheDocument();
    expect(within(rules).getByText('Score 100% on an assessment')).toBeInTheDocument();
    expect(within(rules).getAllByText('+20 XP').length).toBe(2);
    expect(within(rules).getByText('+5 XP')).toBeInTheDocument();

    // XP ledger.
    const ledger = await screen.findByRole('list', { name: 'XP transactions' });
    expect(within(ledger).getByText('Completed an assessment')).toBeInTheDocument();
    expect(within(ledger).getByText(/Assessment completed/)).toBeInTheDocument();
    expect(within(ledger).getByText('+40 XP')).toBeInTheDocument();

    // Verified learning activity.
    const activities = await screen.findByRole('list', { name: 'Learning activity history' });
    expect(within(activities).getByText('Submitted an assessment')).toBeInTheDocument();
    expect(within(activities).getByText(/Assessment submitted/)).toBeInTheDocument();
    expect(within(activities).getByText(/Activity day .*\(UTC\)/)).toBeInTheDocument();
    expect(within(activities).getByText('Verified')).toBeInTheDocument();
    expect(
      screen.getByRole('link', { name: /See your personalised study plan/i }),
    ).toHaveAttribute('href', '/study-plan');
    expect(screen.getByRole('link', { name: 'Assessments' })).toHaveAttribute(
      'href',
      '/assessments',
    );
    expect(screen.getByRole('link', { name: 'Study plan' })).toHaveAttribute(
      'href',
      '/study-plan',
    );
  });

  it('sorts earned badges by unlock time and reports when every badge is earned', async () => {
    apiMocks.getGamificationDashboard.mockResolvedValue(
      makeGamificationDashboard({
        summary: makeGamificationSummary({
          badges_earned: 2,
          badges_total: 2,
        }),
        achievements: [
          makeAchievement({
            id: 'first_assessment',
            name: 'First Assessment',
            earned: true,
            unlocked_at: '2026-12-18T09:30:00Z',
          }),
          makeAchievement({
            id: 'first_perfect_score',
            name: 'First Perfect Score',
            earned: true,
            unlocked_at: '2026-12-20T11:00:00Z',
          }),
        ],
      }),
    );

    renderPage();
    await screen.findByRole('heading', { name: 'Gamified Learning' });

    const earnedList = screen.getByRole('list', { name: 'Earned badges' });
    const items = within(earnedList).getAllByRole('article');
    expect(items[0]).toHaveAccessibleName('First Perfect Score: earned');
    expect(items[1]).toHaveAccessibleName('First Assessment: earned');
    expect(screen.queryByRole('list', { name: 'Locked badges' })).not.toBeInTheDocument();
    expect(screen.getByText('Locked badges (0)')).toBeInTheDocument();
    expect(screen.getByText('All badges in the catalogue have been earned.')).toBeInTheDocument();
  });

  it('shows honest empty states for a brand-new learner with no activity', async () => {
    apiMocks.getGamificationDashboard.mockResolvedValue(
      makeGamificationDashboard({
        summary: makeGamificationSummary({
          total_xp: 0,
          level: makeLevelInfo({
            level: 1,
            title: 'Curious Starter',
            total_xp: 0,
            current_level_xp: 0,
            next_level_xp: 100,
            xp_to_next_level: 100,
            progress_percent: 0,
            is_max_level: false,
          }),
          current_streak: 0,
          best_streak: 0,
          last_activity_date: null,
          active_today: false,
          badges_earned: 0,
          badges_total: 3,
        }),
        achievements: [
          makeAchievement({
            earned: false,
            unlocked_at: null,
            progress_current: 0,
            progress_target: 1,
            progress_percent: 0,
          }),
        ],
        recent_xp: [],
        recent_activities: [],
        stats: {
          assessments_completed: 0,
          total_answered: 0,
          total_correct: 0,
          accuracy: null,
        },
      }),
    );
    apiMocks.listXpHistory.mockResolvedValue(makeXpHistory([]));
    apiMocks.listLearningActivity.mockResolvedValue(makeActivityList([]));

    renderPage();
    await screen.findByRole('heading', { name: 'Gamified Learning' });

    expect(screen.getAllByText('No verified learning activity yet').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/You have 0 XP, no active streak/)).toBeInTheDocument();
    expect(screen.getByText(/No XP yet\. Submit an assessment to start earning XP\./)).toBeInTheDocument();
    expect(screen.getByText(/No active streak yet\./)).toBeInTheDocument();
    expect(screen.getByText('Best streak: 0 days')).toBeInTheDocument();
    expect(screen.queryByText('Active today')).not.toBeInTheDocument();
    expect(screen.getByText('No badges earned yet')).toBeInTheDocument();
    expect(screen.getByText(/No badges earned yet\. Each badge unlocks only/)).toBeInTheDocument();
    expect(
      screen.getByText('No answered questions recorded yet.'),
    ).toBeInTheDocument();
    expect(screen.getByText('No attempts yet')).toBeInTheDocument();
    expect(await screen.findByText('No XP entries yet')).toBeInTheDocument();
    expect(screen.getAllByText('No verified learning activity yet').length).toBe(2);
    expect(screen.queryByRole('navigation', { name: 'XP ledger pagination' })).not.toBeInTheDocument();
    expect(screen.queryByRole('navigation', { name: 'Learning activity pagination' })).not.toBeInTheDocument();
  });

  it('paginates the XP ledger and verified learning activity lists', async () => {
    const user = userEvent.setup();
    apiMocks.listXpHistory.mockImplementation(
      (
        _token: string,
        params: { limit?: number; offset?: number },
      ): Promise<ReturnType<typeof makeXpHistory>> => {
        if ((params.offset ?? 0) === 10) {
          return Promise.resolve(
            makeXpHistory(
              [
                makeXpTransaction({
                  id: 'xp-2',
                  description: 'Earned XP for a correct answer',
                  event_type: 'correct_answer',
                  amount: 5,
                }),
              ],
              { total: 25, limit: 10, offset: 10 },
            ),
          );
        }
        return Promise.resolve(
          makeXpHistory([makeXpTransaction()], { total: 25, limit: 10, offset: 0 }),
        );
      },
    );
    apiMocks.listLearningActivity.mockImplementation(
      (
        _token: string,
        params: { limit?: number; offset?: number },
      ): Promise<ReturnType<typeof makeActivityList>> => {
        if ((params.offset ?? 0) === 10) {
          return Promise.resolve(
            makeActivityList(
              [
                makeLearningActivity({
                  id: 'activity-2',
                  description: 'Second activity day',
                  activity_date: '2026-12-19',
                }),
              ],
              { total: 12, limit: 10, offset: 10 },
            ),
          );
        }
        return Promise.resolve(
          makeActivityList([makeLearningActivity()], { total: 12, limit: 10, offset: 0 }),
        );
      },
    );

    renderPage();
    await screen.findByRole('heading', { name: 'Gamified Learning' });

    expect(await screen.findByText('Showing 1–10 of 25')).toBeInTheDocument();
    const xpNav = screen.getByRole('navigation', { name: 'XP ledger pagination' });
    expect(within(xpNav).getByRole('button', { name: 'Previous' })).toBeDisabled();

    await user.click(within(xpNav).getByRole('button', { name: 'Next' }));
    expect(
      await screen.findByText('Earned XP for a correct answer'),
    ).toBeInTheDocument();
    expect(apiMocks.listXpHistory).toHaveBeenCalledWith(
      'test-token',
      { limit: 10, offset: 10 },
      expect.anything(),
    );
    expect(screen.getByText('Showing 11–20 of 25')).toBeInTheDocument();
    expect(within(xpNav).getByRole('button', { name: 'Previous' })).toBeEnabled();
    expect(within(xpNav).getByRole('button', { name: 'Next' })).toBeEnabled();

    const activityNav = screen.getByRole('navigation', {
      name: 'Learning activity pagination',
    });
    expect(await screen.findByText('Showing 1–10 of 12')).toBeInTheDocument();
    await user.click(within(activityNav).getByRole('button', { name: 'Next' }));
    expect(await screen.findByText('Second activity day')).toBeInTheDocument();
    expect(apiMocks.listLearningActivity).toHaveBeenCalledWith(
      'test-token',
      { limit: 10, offset: 10 },
      expect.anything(),
    );
    expect(screen.getByText('Showing 11–12 of 12')).toBeInTheDocument();
    expect(within(activityNav).getByRole('button', { name: 'Next' })).toBeDisabled();
  });

  it('shows a retryable dashboard error and never fabricates gamification data', async () => {
    const user = userEvent.setup();
    apiMocks.getGamificationDashboard
      .mockRejectedValueOnce(
        new ApiError('Gamification record is temporarily unavailable.', {
          status: 400,
          code: 'bad_request',
        }),
      )
      .mockResolvedValueOnce(makeGamificationDashboard());

    renderPage();

    expect(
      await screen.findByText("We couldn't load your gamification record"),
    ).toBeInTheDocument();
    expect(screen.getByText('Gamification record is temporarily unavailable.')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(
      await screen.findByRole('heading', { name: 'Gamified Learning' }),
    ).toBeInTheDocument();
    expect(apiMocks.getGamificationDashboard).toHaveBeenCalledTimes(2);
  });

  it('shows retryable errors for the XP ledger and activity history independently', async () => {
    const user = userEvent.setup();
    apiMocks.listXpHistory
      .mockRejectedValueOnce(
        new ApiError('Ledger service unavailable.', {
          status: 400,
          code: 'bad_request',
        }),
      )
      .mockResolvedValueOnce(makeXpHistory([makeXpTransaction()]));
    apiMocks.listLearningActivity
      .mockRejectedValueOnce(
        new ApiError('Activity service unavailable.', {
          status: 400,
          code: 'bad_request',
        }),
      )
      .mockResolvedValueOnce(makeActivityList([makeLearningActivity()]));

    renderPage();

    expect(
      await screen.findByText("We couldn't load your XP history"),
    ).toBeInTheDocument();
    expect(screen.getByText('Ledger service unavailable.')).toBeInTheDocument();
    expect(
      await screen.findByText("We couldn't load your learning activity"),
    ).toBeInTheDocument();
    expect(screen.getByText('Activity service unavailable.')).toBeInTheDocument();
    // The dashboard header still renders from its own successful request.
    expect(screen.getByText('145 XP')).toBeInTheDocument();

    const retryButtons = screen.getAllByRole('button', { name: 'Try again' });
    await user.click(retryButtons[0]);
    expect(await screen.findByText('Completed an assessment')).toBeInTheDocument();

    const remainingRetry = screen.getAllByRole('button', { name: 'Try again' });
    await user.click(remainingRetry[0]);
    expect(await screen.findByText('Submitted an assessment')).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument();
    });
  });
});
