import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { DashboardPage } from '@/pages/DashboardPage';
import {
  makeDashboardInsights,
  makeDashboardResponse,
  makeGamificationSummary,
  makeLevelInfo,
  makeOverall,
  makeProfile,
  makeRecommendation,
  makeTopicInsight,
} from '@/test/learningFixtures';

const useDashboardMock = vi.hoisted(() => vi.fn());

vi.mock('@/hooks/useDashboard', () => ({
  useDashboard: useDashboardMock,
}));

function setDashboard(
  overrides: Partial<ReturnType<typeof makeDashboardResponse>> = {},
  state: Partial<{
    isLoading: boolean;
    isError: boolean;
    error: unknown;
    refetch: () => void;
  }> = {},
) {
  const refetch = vi.fn();
  useDashboardMock.mockReturnValue({
    data: makeDashboardResponse(overrides),
    isLoading: false,
    isError: false,
    error: null,
    refetch,
    ...state,
  });
  return refetch;
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={['/']}>
      <DashboardPage />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  useDashboardMock.mockReset();
  setDashboard();
});

describe('DashboardPage', () => {
  it('shows a loading skeleton without rendering profile or assessment data early', () => {
    useDashboardMock.mockReturnValue({
      data: undefined,
      isLoading: true,
      isError: false,
      error: null,
      refetch: vi.fn(),
    });
    renderPage();

    expect(document.querySelector('[aria-busy="true"]')).not.toBeNull();
    expect(screen.queryByRole('heading', { name: /Hello, Meera/ })).not.toBeInTheDocument();
    expect(screen.queryByText('145 XP')).not.toBeInTheDocument();
  });

  it('shows an error state with retry when the dashboard request fails', async () => {
    const user = userEvent.setup();
    const refetch = setDashboard(
      {},
      {
        isError: true,
        error: new Error('The dashboard service is unavailable.'),
      },
    );
    // Even when the query reports an old payload with an error, no data is shown as fresh.
    useDashboardMock.mockReturnValue({
      data: undefined,
      isLoading: false,
      isError: true,
      error: new Error('The dashboard service is unavailable.'),
      refetch,
    });

    renderPage();

    expect(screen.getByText("We couldn't load your dashboard")).toBeInTheDocument();
    expect(screen.getByText('The dashboard service is unavailable.')).toBeInTheDocument();
    expect(screen.queryByText('145 XP')).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it('renders real profile, assessment, insights and gamification data with working links', async () => {
    setDashboard({
      insights: makeDashboardInsights({
        overall: makeOverall({
          total_attempts: 3,
          in_progress_attempts: 1,
        }),
        repeated_mistakes_count: 2,
        recent_attempts: [
          {
            attempt_id: 'attempt-1',
            assessment_id: 'assessment-1',
            assessment_title: 'Operating Systems Check-in',
            status: 'submitted',
            percentage: 75,
            submitted_at: '2026-12-20T09:30:00Z',
          },
          {
            attempt_id: 'attempt-ip',
            assessment_id: 'assessment-2',
            assessment_title: 'Algebra Check-in',
            status: 'in_progress',
            percentage: null,
            submitted_at: null,
          },
        ],
      }),
    });

    renderPage();

    // Welcome header from the persisted profile.
    expect(screen.getByRole('heading', { name: 'Hello, Meera' })).toBeInTheDocument();
    expect(
      screen.getByText('Computer Science and Engineering · Year 2 · Semester 4'),
    ).toBeInTheDocument();
    expect(screen.getByText('Explanations in English')).toBeInTheDocument();
    expect(screen.getByText('visual learner')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /edit profile/i })).toHaveAttribute(
      'href',
      '/profile',
    );

    // Profile metrics.
    expect(screen.getByText('100%')).toBeInTheDocument();
    expect(screen.getByText('All onboarding details are filled in.')).toBeInTheDocument();
    expect(
      screen.getByRole('progressbar', { name: 'Profile completeness: 100%' }),
    ).toHaveAttribute('aria-valuenow', '100');
    expect(screen.getByText('Interests you chose during onboarding.')).toBeInTheDocument();
    expect(screen.getByText('20 days')).toBeInTheDocument();
    expect(
      screen.getByText('Counted from the day your BrainBridge profile was created.'),
    ).toBeInTheDocument();

    // Assessment performance from insights.overall.
    const avgCard = screen.getByText('Overall average').closest('.surface-card') as HTMLElement;
    expect(within(avgCard).getByText('72.50%')).toBeInTheDocument();
    expect(within(avgCard).getByText('2 completed attempts · Best 80%')).toBeInTheDocument();

    const latestCard = screen.getByText('Latest score').closest('.surface-card') as HTMLElement;
    expect(within(latestCard).getByText('75%')).toBeInTheDocument();
    expect(within(latestCard).getByText('Trend: Improving (+12.5 points)')).toBeInTheDocument();

    const accuracyCard = screen.getByText('Answer accuracy').closest('.surface-card') as HTMLElement;
    expect(within(accuracyCard).getByText('75%')).toBeInTheDocument();
    expect(within(accuracyCard).getByText('6 correct of 8 answered')).toBeInTheDocument();

    const completedCard = screen.getByText('Completed attempts').closest('.surface-card') as HTMLElement;
    expect(within(completedCard).getByText('2')).toBeInTheDocument();
    expect(within(completedCard).getByText('1 in progress · 3 total started')).toBeInTheDocument();

    // Recent activity, including an in-progress attempt to resume.
    const recent = screen.getByRole('list', { name: 'Recent assessment activity' });
    expect(within(recent).getByText('Operating Systems Check-in')).toBeInTheDocument();
    expect(within(recent).getByText('Submitted')).toBeInTheDocument();
    expect(within(recent).getByText('75%')).toBeInTheDocument();
    expect(
      within(recent).getByRole('link', {
        name: 'View results for Operating Systems Check-in',
      }),
    ).toHaveAttribute('href', '/assessments/assessment-1/results/attempt-1');
    expect(within(recent).getByText('Algebra Check-in')).toBeInTheDocument();
    expect(within(recent).getByText('In progress')).toBeInTheDocument();
    expect(within(recent).getByText('Not submitted yet')).toBeInTheDocument();
    expect(
      within(recent).getByRole('link', { name: 'Resume attempt for Algebra Check-in' }),
    ).toHaveAttribute('href', '/assessments/assessment-2?attempt=attempt-ip');

    // Suggested next activity.
    const suggestionCard = screen
      .getByText('Suggested next activity')
      .closest('.surface-card') as HTMLElement;
    expect(
      within(suggestionCard).getByRole('article', {
        name: 'Revisit repeated mistakes in Deadlock',
      }),
    ).toBeInTheDocument();
    expect(
      within(suggestionCard).getByRole('link', {
        name: 'Practise this topic: Revisit repeated mistakes in Deadlock',
      }),
    ).toHaveAttribute('href', '/assessments?topic=Deadlock');
    expect(
      within(suggestionCard).getByRole('link', {
        name: /see all insights and recommendations/i,
      }),
    ).toHaveAttribute('href', '/study-plan');

    // Strongest topics and topics to revisit (only with enough evidence).
    const strengths = screen.getByRole('list', { name: 'Strongest topics' });
    expect(within(strengths).getByText('Operating Systems')).toBeInTheDocument();
    expect(within(strengths).getByText('Strength')).toBeInTheDocument();
    expect(within(strengths).getByText('83%')).toBeInTheDocument();
    const focus = screen.getByRole('list', { name: 'Topics to revisit' });
    expect(within(focus).getByText('Deadlock')).toBeInTheDocument();
    expect(within(focus).getByText('Needs improvement')).toBeInTheDocument();
    expect(within(focus).getByText('50%')).toBeInTheDocument();
    expect(
      screen.getByText(
        '2 repeated-mistake topics detected from answers missed across multiple assessments.',
      ),
    ).toBeInTheDocument();

    // Gamification summary.
    const gamificationCard = screen
      .getByText('XP, streaks & achievements')
      .closest('.surface-card') as HTMLElement;
    expect(within(gamificationCard).getByText('Level 2')).toBeInTheDocument();
    expect(within(gamificationCard).getByText('Focused Learner')).toBeInTheDocument();
    expect(within(gamificationCard).getByText('145 XP')).toBeInTheDocument();
    expect(
      within(gamificationCard).getByRole('progressbar', { name: 'Progress to next level' }),
    ).toHaveAttribute('aria-valuenow', '30');
    expect(within(gamificationCard).getByText('105 XP to level 3.')).toBeInTheDocument();
    expect(within(gamificationCard).getAllByText('3 days').length).toBe(1);
    expect(within(gamificationCard).getByText('Current streak')).toBeInTheDocument();
    expect(within(gamificationCard).getByText('5 days')).toBeInTheDocument();
    expect(within(gamificationCard).getByText('Best streak')).toBeInTheDocument();
    expect(within(gamificationCard).getByText('1/3')).toBeInTheDocument();
    expect(within(gamificationCard).getByText('Badges')).toBeInTheDocument();
    expect(
      within(gamificationCard).getByText(/Last verified activity: .*\(UTC\)/),
    ).toBeInTheDocument();
    expect(
      within(gamificationCard).getByRole('link', { name: 'View XP & badges' }),
    ).toHaveAttribute('href', '/gamification');
    expect(
      within(gamificationCard).getByRole('link', { name: 'My progress' }),
    ).toHaveAttribute('href', '/progress');

    // Learning focus, weekly plan and bound resources.
    expect(screen.getByText('Your learning focus')).toBeInTheDocument();
    expect(screen.getByText('Programming')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Manage interests' })).toHaveAttribute(
      'href',
      '/profile',
    );
    expect(screen.getByRole('link', { name: 'Open study plan' })).toHaveAttribute(
      'href',
      '/study-plan',
    );
    expect(screen.getByRole('link', { name: /take an assessment/i })).toHaveAttribute(
      'href',
      '/assessments',
    );
    expect(
      screen.getByRole('link', { name: 'Discover recommended books' }),
    ).toHaveAttribute('href', '/books');
    expect(
      screen.getByRole('link', { name: 'Watch recommended videos' }),
    ).toHaveAttribute('href', '/videos');

    // Quick access uses the shared navigation config.
    const quickAccess = screen
      .getByRole('heading', { name: 'Quick access' })
      .closest('section') as HTMLElement;
    expect(
      within(quickAccess).getByRole('link', { name: 'Weekly Assessments' }),
    ).toHaveAttribute('href', '/assessments');
    expect(
      within(quickAccess).getByRole('link', { name: 'Gamified Learning' }),
    ).toHaveAttribute('href', '/gamification');
    expect(
      within(quickAccess).getByRole('link', { name: 'Study Plan' }),
    ).toHaveAttribute('href', '/study-plan');
  });

  it('shows honest empty states for a new learner without inventing progress', () => {
    setDashboard({
      profile: makeProfile({ interests: [] }),
      metrics: { profile_completeness: 60, interests_count: 0, member_since_days: 0 },
      gamification: makeGamificationSummary({
        total_xp: 0,
        level: makeLevelInfo({
          level: 1,
          title: 'Curious Starter',
          total_xp: 0,
          current_level_xp: 0,
          next_level_xp: 100,
          xp_to_next_level: 100,
          progress_percent: 0,
        }),
        current_streak: 0,
        best_streak: 0,
        last_activity_date: null,
        active_today: false,
        badges_earned: 0,
        badges_total: 3,
      }),
      insights: makeDashboardInsights({
        overall: makeOverall({
          total_attempts: 0,
          completed_attempts: 0,
          in_progress_attempts: 0,
          average_percentage: null,
          best_percentage: null,
          latest_percentage: null,
          total_answered: 0,
          total_correct: 0,
          total_incorrect: 0,
          total_needs_review: 0,
          accuracy: null,
          trend: 'not_enough_data',
          trend_delta_points: null,
        }),
        strongest_topics: [],
        topics_to_revisit: [],
        repeated_mistakes_count: 0,
        suggested_next_activity: null,
        recent_attempts: [],
        insufficient_data: ['Submit an assessment to unlock insights.'],
      }),
    });

    renderPage();

    expect(screen.getByText('60%')).toBeInTheDocument();
    expect(
      screen.getByText('Complete your onboarding fields to finish your profile.'),
    ).toBeInTheDocument();
    expect(screen.getByText('No interests selected yet.')).toBeInTheDocument();
    expect(screen.getByText('Today')).toBeInTheDocument();

    expect(screen.getByText('No submitted assessment results yet')).toBeInTheDocument();
    expect(
      screen.getByText(/Scores, topic-level performance and trend analysis are calculated only from submitted attempts/),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole('heading', { name: 'Strongest topics' }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole('heading', { name: 'Recent activity' }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText('72.50%')).not.toBeInTheDocument();

    expect(screen.getByText('Level 1')).toBeInTheDocument();
    expect(screen.getByText('Curious Starter')).toBeInTheDocument();
    expect(screen.getByText('0 XP')).toBeInTheDocument();
    expect(screen.getByText('No XP yet. 100 XP to reach level 2.')).toBeInTheDocument();
    expect(
      screen.getByText(
        'No XP, streak or badge records yet. These begin only after verified learning activities are completed.',
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Last verified activity/)).not.toBeInTheDocument();

    expect(screen.getByText('No interests selected')).toBeInTheDocument();
    expect(
      screen.getByText('Add interests in your profile so recommendations can be relevant.'),
    ).toBeInTheDocument();
  });

  it('degrades honestly when gamification or insights are unavailable', () => {
    setDashboard({ gamification: null, insights: null });

    renderPage();

    expect(screen.getByText('Assessment performance is not available yet')).toBeInTheDocument();
    expect(
      screen.getByText(
        /Your overall score, topic strengths, topics to revisit and recent attempts will appear here after real assessment activity is stored for your profile\./,
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /view weekly assessments/i })).toHaveAttribute(
      'href',
      '/assessments',
    );
    expect(
      screen.getByText(
        'XP, streak and achievement records are not available yet. They begin only after verified learning activity is recorded — nothing is estimated.',
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Open gamification' })).toHaveAttribute(
      'href',
      '/gamification',
    );
  });

  it('shows empty category states when assessment data exists but has no topics or suggestions yet', () => {
    setDashboard({
      insights: makeDashboardInsights({
        strongest_topics: [],
        topics_to_revisit: [],
        repeated_mistakes_count: 0,
        suggested_next_activity: null,
        recent_attempts: [],
        insufficient_data: ['Not enough graded answers for topic classification.'],
      }),
    });

    renderPage();

    expect(screen.getByText('No strongest topics yet')).toBeInTheDocument();
    expect(screen.getByText('No topics flagged for revision')).toBeInTheDocument();
    expect(screen.getByText('No recent assessment activity')).toBeInTheDocument();
    expect(screen.getByText('No suggestion yet')).toBeInTheDocument();
    expect(
      screen.getByText(
        /Not enough data yet for some analysis: Not enough graded answers for topic classification\./,
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/repeated-mistake topic/)).not.toBeInTheDocument();
  });

  it('renders a single strongest topic and a single repeated-mistake note correctly for pluralisation', () => {
    setDashboard({
      insights: makeDashboardInsights({
        strongest_topics: [makeTopicInsight({ graded: 2, accuracy: 0.5, status: 'developing' })],
        topics_to_revisit: [makeTopicInsight({ topic: 'Deadlock', graded: 2, accuracy: null, status: 'developing' })],
        repeated_mistakes_count: 1,
        suggested_next_activity: makeRecommendation(),
      }),
    });

    renderPage();

    // Topics without enough graded answers are not presented with an accuracy figure.
    const strengths = screen.getByRole('list', { name: 'Strongest topics' });
    expect(within(strengths).getByText('2 graded')).toBeInTheDocument();
    expect(within(strengths).queryByText('50%')).not.toBeInTheDocument();
    const focus = screen.getByRole('list', { name: 'Topics to revisit' });
    expect(within(focus).getByText('2 graded')).toBeInTheDocument();
    expect(
      screen.getByText(
        '1 repeated-mistake topic detected from answers missed across multiple assessments.',
      ),
    ).toBeInTheDocument();
  });
});
