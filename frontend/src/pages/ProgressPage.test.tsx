import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ProgressPage } from '@/pages/ProgressPage';
import {
  makeDashboardInsights,
  makeDashboardResponse,
  makeGamificationSummary,
  makeLevelInfo,
  makeOverall,
  makeProfile,
  makeTopicInsight,
} from '@/test/learningFixtures';

const useDashboardMock = vi.hoisted(() => vi.fn());

vi.mock('@/hooks/useDashboard', () => ({
  useDashboard: useDashboardMock,
}));

function renderPage() {
  return render(
    <MemoryRouter initialEntries={['/progress']}>
      <ProgressPage />
    </MemoryRouter>,
  );
}

function setDashboard(
  overrides: Partial<ReturnType<typeof makeDashboardResponse>> = {},
) {
  const refetch = vi.fn();
  useDashboardMock.mockReturnValue({
    data: makeDashboardResponse(overrides),
    isLoading: false,
    isError: false,
    error: null,
    refetch,
  });
  return refetch;
}

beforeEach(() => {
  useDashboardMock.mockReset();
  setDashboard();
});

describe('ProgressPage', () => {
  it('shows loading skeletons before any progress data is available', () => {
    useDashboardMock.mockReturnValue({
      data: undefined,
      isLoading: true,
      isError: false,
      error: null,
      refetch: vi.fn(),
    });

    renderPage();

    expect(document.querySelectorAll('.animate-pulse').length).toBeGreaterThan(0);
    expect(screen.queryByRole('heading', { name: 'My Progress' })).not.toBeInTheDocument();
  });

  it('shows an error with retry using the API error message', async () => {
    const user = userEvent.setup();
    const refetch = vi.fn();
    useDashboardMock.mockReturnValue({
      data: undefined,
      isLoading: false,
      isError: true,
      error: new Error('Progress service unavailable.'),
      refetch,
    });

    renderPage();

    expect(screen.getByText("We couldn't load your progress")).toBeInTheDocument();
    expect(screen.getByText('Progress service unavailable.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it('uses a safe fallback message when the error is not an Error instance', () => {
    useDashboardMock.mockReturnValue({
      data: undefined,
      isLoading: false,
      isError: true,
      error: 'unexpected',
      refetch: vi.fn(),
    });

    renderPage();
    expect(screen.getByText('The BrainBridge API did not respond.')).toBeInTheDocument();
  });

  it('renders persisted profile completeness, interests, assessment insights and gamification', () => {
    renderPage();

    expect(screen.getByRole('heading', { name: 'My Progress' })).toBeInTheDocument();

    // Profile completeness.
    expect(
      screen.getByText('Everything required for personalisation is filled in.'),
    ).toBeInTheDocument();
    const completenessBar = screen.getByRole('progressbar', {
      name: 'Profile completeness',
    });
    expect(completenessBar).toHaveAttribute('aria-valuenow', '100');

    // Selected interests.
    expect(screen.getByText('Programming')).toBeInTheDocument();

    // Assessment-derived metrics.
    expect(screen.getByText('Average score')).toBeInTheDocument();
    expect(screen.getByText('72.50%')).toBeInTheDocument();
    expect(screen.getByText('2 completed attempts')).toBeInTheDocument();
    expect(screen.getAllByText('75%').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('Improving')).toBeInTheDocument();
    expect(screen.getByText('6/8 answered correct')).toBeInTheDocument();
    expect(screen.getByText('80%')).toBeInTheDocument();
    expect(screen.getByText('Across submitted attempts')).toBeInTheDocument();

    // Topic lists with evidence notes and accuracy only when enough graded answers.
    const strengths = screen.getByRole('list', { name: 'Progress strongest topics' });
    expect(within(strengths).getByText('Operating Systems')).toBeInTheDocument();
    expect(within(strengths).getByText('Strength')).toBeInTheDocument();
    expect(within(strengths).getByText('83%')).toBeInTheDocument();
    const focus = screen.getByRole('list', { name: 'Progress topics to revisit' });
    expect(within(focus).getByText('Deadlock')).toBeInTheDocument();
    expect(within(focus).getByText('Needs improvement')).toBeInTheDocument();
    expect(within(focus).getByText('50%')).toBeInTheDocument();

    expect(
      screen.getByRole('link', { name: 'View recommendations and study plan' }),
    ).toHaveAttribute('href', '/study-plan');
    expect(
      screen.getByRole('link', { name: 'Practise with a new assessment' }),
    ).toHaveAttribute('href', '/assessments');

    // Gamification summary.
    expect(screen.getByText('Level 2')).toBeInTheDocument();
    expect(screen.getByText('Focused Learner')).toBeInTheDocument();
    expect(screen.getByText('145 XP total')).toBeInTheDocument();
    expect(screen.getByText('Consecutive verified UTC days.')).toBeInTheDocument();
    expect(screen.getByText('5 days')).toBeInTheDocument();
    expect(screen.getByText('Longest verified run.')).toBeInTheDocument();
    expect(screen.getByText('1 / 3')).toBeInTheDocument();
    expect(screen.getByText('Verified achievements.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Open gamification' })).toHaveAttribute(
      'href',
      '/gamification',
    );
  });

  it('shows insufficient-data messages and hides accuracy for topics with fewer than 3 graded answers', () => {
    setDashboard({
      insights: makeDashboardInsights({
        strongest_topics: [
          makeTopicInsight({
            topic: 'Databases',
            graded: 2,
            accuracy: 0.5,
            status: 'developing',
            evidence_note: 'Only 2 graded answers so far.',
          }),
        ],
        topics_to_revisit: [
          makeTopicInsight({
            topic: 'Deadlock',
            graded: 2,
            accuracy: null,
            status: 'developing',
            evidence_note: 'Not enough graded answers yet.',
          }),
        ],
      }),
    });

    // Replace the shared insights object with one carrying insufficient_data notes.
    useDashboardMock.mockReturnValue({
      data: makeDashboardResponse({
        insights: {
          ...makeDashboardInsights({
            strongest_topics: [
              makeTopicInsight({
                topic: 'Databases',
                graded: 2,
                accuracy: 0.5,
                status: 'developing',
                evidence_note: 'Only 2 graded answers so far.',
              }),
            ],
            topics_to_revisit: [
              makeTopicInsight({
                topic: 'Deadlock',
                graded: 2,
                accuracy: null,
                status: 'developing',
                evidence_note: 'Not enough graded answers yet.',
              }),
            ],
          }),
          insufficient_data: ['Some question types have too few graded answers.'],
        },
      }),
      isLoading: false,
      isError: false,
      error: null,
      refetch: vi.fn(),
    });

    renderPage();

    expect(
      screen.getByText(
        'Not enough data yet for some analyses: Some question types have too few graded answers.',
      ),
    ).toBeInTheDocument();
    const strengths = screen.getByRole('list', { name: 'Progress strongest topics' });
    expect(within(strengths).getByText('2 graded')).toBeInTheDocument();
    expect(within(strengths).queryByText('50%')).not.toBeInTheDocument();
    const focus = screen.getByRole('list', { name: 'Progress topics to revisit' });
    expect(within(focus).getByText('2 graded')).toBeInTheDocument();
    expect(within(focus).queryByText('50%')).not.toBeInTheDocument();
  });

  it('shows honest empty states when there are no assessment results, topics or gamification records', () => {
    setDashboard({
      metrics: { profile_completeness: 60, interests_count: 0, member_since_days: 0 },
      profile: makeProfile({ interests: [] }),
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
        recent_attempts: [],
        suggested_next_activity: null,
        insufficient_data: [],
      }),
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
    });

    renderPage();

    expect(screen.getByText('60%')).toBeInTheDocument();
    expect(
      screen.getByText('Finish your onboarding details to reach 100%.'),
    ).toBeInTheDocument();
    expect(screen.getByText('No interests selected yet.')).toBeInTheDocument();

    expect(screen.getByText('No assessment results yet')).toBeInTheDocument();
    expect(
      screen.getByText(/Overall performance, topic strengths, topics to revisit and repeated mistakes appear after you submit a real assessment/),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Take an assessment' })).toHaveAttribute(
      'href',
      '/assessments',
    );
    expect(screen.getByRole('link', { name: 'Study plan' })).toHaveAttribute(
      'href',
      '/study-plan',
    );

    expect(screen.getByText('Level 1')).toBeInTheDocument();
    expect(screen.getByText('Curious Starter')).toBeInTheDocument();
    expect(screen.getByText('0 XP total')).toBeInTheDocument();
    expect(screen.getByText('No active streak yet.')).toBeInTheDocument();
    expect(screen.getAllByText('0 days').length).toBe(2);
    expect(screen.getByText('0 / 3')).toBeInTheDocument();
    expect(screen.getByText('No badges unlocked yet.')).toBeInTheDocument();
    expect(
      screen.getByText(
        'No XP, streak or badge records yet. Submit an assessment to start earning verified rewards.',
      ),
    ).toBeInTheDocument();
  });

  it('renders honest empty topic and unavailable-gamification states when data exists but categories are empty', () => {
    setDashboard({
      insights: makeDashboardInsights({
        strongest_topics: [],
        topics_to_revisit: [],
      }),
      gamification: null,
    });

    renderPage();

    expect(
      screen.getByText(
        'No topic has enough graded answers with 75% or higher accuracy to be classified as a strength yet.',
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        'No topic is currently flagged for revision based on repeated low-accuracy evidence.',
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        'No XP, streak or achievement records are available yet. They begin once verified learning activities are completed.',
      ),
    ).toBeInTheDocument();
  });

  it('handles singular attempt and streak labels', () => {
    setDashboard({
      insights: makeDashboardInsights({
        overall: makeOverall({
          completed_attempts: 1,
          total_attempts: 1,
          in_progress_attempts: 1,
        }),
      }),
      gamification: makeGamificationSummary({
        current_streak: 1,
        best_streak: 1,
      }),
    });

    renderPage();

    expect(screen.getByText('1 completed attempt')).toBeInTheDocument();
    expect(screen.getByText('1 attempt in progress')).toBeInTheDocument();
    // Current and best streak both show the singular label.
    expect(screen.getAllByText('1 day').length).toBe(2);
  });

  it('uses fallback labels for unscored metrics before any completed percentage exists', () => {
    setDashboard({
      insights: makeDashboardInsights({
        overall: makeOverall({
          completed_attempts: 1,
          total_attempts: 2,
          average_percentage: null,
          best_percentage: null,
          latest_percentage: null,
          total_answered: 3,
          total_correct: 3,
          accuracy: null,
          trend: 'not_enough_data',
        }),
      }),
    });

    renderPage();

    expect(screen.getAllByText('Not scored yet').length).toBe(3);
    expect(screen.getByText('Not enough graded answers')).toBeInTheDocument();
    expect(screen.getByText('Not enough data')).toBeInTheDocument();
    expect(screen.getByText('3/3 answered correct')).toBeInTheDocument();
  });
});
