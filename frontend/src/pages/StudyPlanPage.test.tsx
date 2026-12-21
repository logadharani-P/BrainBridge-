import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ToastProvider } from '@/context/ToastContext';
import { StudyPlanPage } from '@/pages/StudyPlanPage';
import { ApiError } from '@/services/api';
import {
  makeInsights,
  makeOverall,
  makeRecommendation,
  makeStudyPlan,
  makeStudyPlanItem,
  makeStudyPlanResponse,
  makeTopicInsight,
} from '@/test/learningFixtures';

const apiMocks = vi.hoisted(() => ({
  getLearningInsights: vi.fn(),
  getStudyPlan: vi.fn(),
  generateStudyPlan: vi.fn(),
  completeStudyPlanItem: vi.fn(),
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
    <MemoryRouter initialEntries={['/study-plan']}>
      <ToastProvider>
        <QueryClientProvider client={queryClient}>
          <StudyPlanPage />
        </QueryClientProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  Object.values(apiMocks).forEach((mock) => mock.mockReset());
  apiMocks.getLearningInsights.mockResolvedValue(makeInsights());
  apiMocks.getStudyPlan.mockResolvedValue(makeStudyPlanResponse());
  apiMocks.generateStudyPlan.mockResolvedValue(makeStudyPlan());
  apiMocks.completeStudyPlanItem.mockResolvedValue(
    makeStudyPlanItem({ completed: true, completed_at: '2026-12-22T10:00:00Z' }),
  );
});

describe('StudyPlanPage', () => {
  it('shows loading states for the weekly plan and insights independently', async () => {
    let resolveInsights!: (value: ReturnType<typeof makeInsights>) => void;
    let resolvePlan!: (value: ReturnType<typeof makeStudyPlanResponse>) => void;
    apiMocks.getLearningInsights.mockReturnValue(
      new Promise((resolve) => {
        resolveInsights = resolve;
      }),
    );
    apiMocks.getStudyPlan.mockReturnValue(
      new Promise((resolve) => {
        resolvePlan = resolve;
      }),
    );

    renderPage();

    expect(screen.getByRole('heading', { name: 'Study Plan' })).toBeInTheDocument();
    expect(screen.getByText('Loading your study plan…')).toBeInTheDocument();
    expect(screen.getByText('Loading learning insights…')).toBeInTheDocument();
    expect(
      screen.queryByRole('heading', { name: 'Recommended next steps' }),
    ).not.toBeInTheDocument();

    resolvePlan(makeStudyPlanResponse());
    expect(
      await screen.findByRole('list', { name: 'Weekly study plan tasks' }),
    ).toBeInTheDocument();
    expect(screen.queryByText('Loading your study plan…')).not.toBeInTheDocument();
    expect(screen.getByText('Loading learning insights…')).toBeInTheDocument();

    resolveInsights(makeInsights());
    expect(
      await screen.findByRole('heading', { name: 'Overall assessment performance' }),
    ).toBeInTheDocument();
    expect(screen.queryByText('Loading learning insights…')).not.toBeInTheDocument();
  });

  it('generates a weekly plan from the no-plan state and renders it', async () => {
    const user = userEvent.setup();
    const noPlan = makeStudyPlanResponse({ plan: null, can_generate: true });
    apiMocks.getStudyPlan.mockResolvedValue(noPlan);

    renderPage();

    expect(
      await screen.findByText('No study plan for this week yet'),
    ).toBeInTheDocument();
    expect(screen.getByText(noPlan.note)).toBeInTheDocument();
    expect(screen.getByText(/Week of .* – /)).toBeInTheDocument();
    const generateButton = screen.getByRole('button', {
      name: "Generate this week's plan",
    });
    expect(generateButton).toBeEnabled();

    await user.click(generateButton);

    await waitFor(() => {
      expect(apiMocks.generateStudyPlan).toHaveBeenCalledWith('test-token');
    });
    const tasks = await screen.findByRole('list', {
      name: 'Weekly study plan tasks',
    });
    expect(
      within(tasks).getByText('Revisit repeated mistakes in Deadlock'),
    ).toBeInTheDocument();
    expect(screen.queryByText('No study plan for this week yet')).not.toBeInTheDocument();
  });

  it('disables plan generation when the server says it is not allowed and surfaces generation errors', async () => {
    const user = userEvent.setup();
    apiMocks.getStudyPlan.mockResolvedValue(
      makeStudyPlanResponse({
        plan: null,
        can_generate: true,
        note: 'Generate a plan from your real data.',
      }),
    );
    apiMocks.generateStudyPlan.mockRejectedValueOnce(
      new ApiError('Too many plan generation requests.', {
        status: 429,
        code: 'rate_limited',
      }),
    );

    renderPage();
    expect(
      await screen.findByText('No study plan for this week yet'),
    ).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: "Generate this week's plan" }));

    expect(await screen.findByText('Too many requests')).toBeInTheDocument();
    expect(screen.getByText('Too many plan generation requests.')).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: "Generate this week's plan" }),
    ).toBeEnabled();
  });

  it('shows a locked no-plan state when generation is unavailable', async () => {
    apiMocks.getStudyPlan.mockResolvedValue(
      makeStudyPlanResponse({
        plan: null,
        can_generate: false,
        note: 'A plan for this week was already locked in.',
      }),
    );

    renderPage();
    expect(
      await screen.findByText('No study plan for this week yet'),
    ).toBeInTheDocument();
    expect(screen.getByText('A plan for this week was already locked in.')).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: "Generate this week's plan" }),
    ).toBeDisabled();
  });

  it('shows the plan progress, real task reasons, targets, suggestion-only items and complete tasks', async () => {
    const assessmentItem = makeStudyPlanItem({
      id: 'plan-item-1',
      title: 'Revisit repeated mistakes in Deadlock',
      topic: 'Deadlock',
      target_label: 'Deadlock topic assessment',
      can_mark_complete: true,
      completed: false,
    });
    const reviewItem = makeStudyPlanItem({
      id: 'plan-item-2',
      position: 1,
      title: 'Review Operating Systems Notes.pdf',
      reason: 'Uploaded document matches your selected interests.',
      topic: null,
      activity_type: 'review',
      priority: 'low',
      target_type: 'document',
      target_id: 'doc-1',
      target_label: 'Operating Systems Notes.pdf',
      completion_rule: 'none',
      can_mark_complete: false,
      completed: false,
    });
    const resourceItem = makeStudyPlanItem({
      id: 'plan-item-3',
      position: 2,
      title: 'Explore programming books',
      reason: 'Matches your Programming interest.',
      topic: null,
      activity_type: 'resource',
      priority: 'medium',
      target_type: 'interest',
      target_id: 'Programming',
      target_label: null,
      completion_rule: 'none',
      can_mark_complete: false,
      completed: false,
    });
    const completedItem = makeStudyPlanItem({
      id: 'plan-item-4',
      position: 3,
      title: 'Complete an Operating Systems check-in',
      topic: 'Operating Systems',
      target_label: 'New assessment',
      can_mark_complete: true,
      completed: true,
      completed_at: '2026-12-21T12:00:00Z',
      completion_reference_id: 'attempt-9',
    });

    apiMocks.getStudyPlan.mockResolvedValue(
      makeStudyPlanResponse({
        plan: makeStudyPlan({
          items: [assessmentItem, reviewItem, resourceItem, completedItem],
          completed_count: 1,
          total_count: 4,
          completion_percent: 25,
        }),
        note: 'Created from verified activity this week.',
      }),
    );

    renderPage();

    const tasks = await screen.findByRole('list', { name: 'Weekly study plan tasks' });
    expect(
      within(tasks).getByText('Revisit repeated mistakes in Deadlock'),
    ).toBeInTheDocument();
    expect(screen.getByText('Created from verified activity this week.')).toBeInTheDocument();
    expect(screen.getByText(/Week of .* – /)).toBeInTheDocument();
    expect(screen.getByText('1 of 4 tasks completed')).toBeInTheDocument();
    expect(screen.getByText('25% complete')).toBeInTheDocument();
    expect(
      screen.getByRole('progressbar', { name: 'Weekly study plan completion' }),
    ).toHaveAttribute('aria-valuenow', '25');

    const assessmentRow = within(tasks)
      .getByText('Revisit repeated mistakes in Deadlock')
      .closest('li') as HTMLElement;
    expect(within(assessmentRow).getByText('Open')).toBeInTheDocument();
    expect(within(assessmentRow).getByText('Assessment')).toBeInTheDocument();
    expect(within(assessmentRow).getByText('High priority')).toBeInTheDocument();
    expect(within(assessmentRow).getByText('Deadlock')).toBeInTheDocument();
    expect(
      within(assessmentRow).getByText('2 incorrect answers across 2 assessments (50% accuracy).'),
    ).toBeInTheDocument();
    expect(within(assessmentRow).getByText('Target: Deadlock topic assessment')).toBeInTheDocument();
    expect(
      within(assessmentRow).getByRole('button', { name: 'Verify & mark complete' }),
    ).toBeEnabled();
    expect(
      within(assessmentRow).getByRole('link', {
        name: 'Open matching assessment for Revisit repeated mistakes in Deadlock',
      }),
    ).toHaveAttribute('href', '/assessments?topic=Deadlock');

    const reviewRow = within(tasks)
      .getByText('Review Operating Systems Notes.pdf')
      .closest('li') as HTMLElement;
    expect(within(reviewRow).getByText('Suggestion only')).toBeInTheDocument();
    expect(within(reviewRow).queryByRole('button')).not.toBeInTheDocument();
    expect(within(reviewRow).getByRole('link', { name: 'Open study materials' })).toHaveAttribute(
      'href',
      '/materials',
    );
    expect(within(reviewRow).getByText(/suggestion only and has no verified completion event/)).toBeInTheDocument();

    const resourceRow = within(tasks)
      .getByText('Explore programming books')
      .closest('li') as HTMLElement;
    expect(within(resourceRow).getByText('Resource')).toBeInTheDocument();
    expect(within(resourceRow).getByText('Medium priority')).toBeInTheDocument();
    expect(within(resourceRow).getByRole('link', { name: 'Explore resources' })).toHaveAttribute(
      'href',
      '/books',
    );
    expect(within(resourceRow).queryByRole('button')).not.toBeInTheDocument();

    const completedRow = within(tasks)
      .getByText('Complete an Operating Systems check-in')
      .closest('li') as HTMLElement;
    expect(within(completedRow).getByText('Completed')).toBeInTheDocument();
    expect(within(completedRow).getByText(/Verified and completed/)).toBeInTheDocument();
    expect(within(completedRow).queryByRole('button')).not.toBeInTheDocument();
    expect(within(completedRow).queryByRole('link')).not.toBeInTheDocument();
  });

  it('verifies and completes a supported plan item, updating progress from server data', async () => {
    const user = userEvent.setup();
    const openItem = makeStudyPlanItem({ completed: false });
    const completedItem = makeStudyPlanItem({
      completed: true,
      completed_at: '2026-12-22T10:00:00Z',
      completion_reference_id: 'attempt-2',
    });
    const initialPlan = makeStudyPlan({
      items: [openItem],
      completed_count: 0,
      total_count: 1,
      completion_percent: 0,
    });
    const updatedPlan = makeStudyPlan({
      items: [completedItem],
      completed_count: 1,
      total_count: 1,
      completion_percent: 100,
      updated_at: '2026-12-22T10:00:00Z',
    });
    apiMocks.getStudyPlan
      .mockResolvedValueOnce(makeStudyPlanResponse({ plan: initialPlan }))
      .mockResolvedValue(makeStudyPlanResponse({ plan: updatedPlan }));
    apiMocks.completeStudyPlanItem.mockResolvedValue(completedItem);

    renderPage();
    await screen.findByRole('button', { name: 'Verify & mark complete' });
    expect(screen.getByText('0 of 1 tasks completed')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Verify & mark complete' }));

    await waitFor(() => {
      expect(apiMocks.completeStudyPlanItem).toHaveBeenCalledWith(
        'test-token',
        'plan-item-1',
      );
    });
    expect(await screen.findByText('Completed')).toBeInTheDocument();
    expect(screen.getByText('1 of 1 tasks completed')).toBeInTheDocument();
    expect(screen.getByText('100% complete')).toBeInTheDocument();
    expect(
      screen.getByRole('progressbar', { name: 'Weekly study plan completion' }),
    ).toHaveAttribute('aria-valuenow', '100');
    expect(
      screen.queryByRole('button', { name: 'Verify & mark complete' }),
    ).not.toBeInTheDocument();
    expect(screen.getByText(/Verified and completed/)).toBeInTheDocument();
  });

  it('shows a verified-activity error for an unsupported completion and allows retrying', async () => {
    const user = userEvent.setup();
    const completedItem = makeStudyPlanItem({
      completed: true,
      completed_at: '2026-12-22T10:00:00Z',
    });
    apiMocks.completeStudyPlanItem
      .mockRejectedValueOnce(
        new ApiError(
          'A matching submitted assessment is required before this task can be marked complete.',
          { status: 409, code: 'verified_activity_required' },
        ),
      )
      .mockResolvedValueOnce(completedItem);
    apiMocks.getStudyPlan
      .mockResolvedValueOnce(makeStudyPlanResponse())
      .mockResolvedValue(
        makeStudyPlanResponse({
          plan: makeStudyPlan({
            items: [completedItem],
            completed_count: 1,
            total_count: 1,
            completion_percent: 100,
          }),
        }),
      );

    renderPage();
    await user.click(
      await screen.findByRole('button', { name: 'Verify & mark complete' }),
    );

    expect(await screen.findByText('Verified activity required')).toBeInTheDocument();
    expect(
      screen.getByText(
        'A matching submitted assessment is required before this task can be marked complete.',
      ),
    ).toBeInTheDocument();
    expect(screen.getByText('0 of 1 tasks completed')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Verify & mark complete' }));
    expect(await screen.findByText('Completed')).toBeInTheDocument();
    expect(screen.queryByText('Verified activity required')).not.toBeInTheDocument();
    expect(apiMocks.completeStudyPlanItem).toHaveBeenCalledTimes(2);
  });

  it('checks for verified completions on demand', async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByRole('list', { name: 'Weekly study plan tasks' });

    await user.click(
      screen.getByRole('button', { name: 'Check for verified completions' }),
    );
    await waitFor(() => {
      expect(apiMocks.getStudyPlan).toHaveBeenCalledTimes(2);
    });
  });

  it('renders overall performance, strengths, revisit topics, repeated mistakes, weak question types, trend and recommendations', async () => {
    const insights = makeInsights({
      overall: makeOverall({
        in_progress_attempts: 1,
        total_attempts: 3,
        total_answered: 10,
        total_correct: 7,
        total_incorrect: 3,
        total_needs_review: 1,
      }),
      insufficient_data: ['Question-type analysis needs at least 3 graded answers per type.'],
    });
    apiMocks.getLearningInsights.mockResolvedValue(insights);

    renderPage();

    expect(
      await screen.findByRole('heading', { name: 'Overall assessment performance' }),
    ).toBeInTheDocument();
    expect(screen.getByText('72.50%')).toBeInTheDocument();
    expect(screen.getByText('2 completed attempts')).toBeInTheDocument();
    expect(screen.getByText('80%')).toBeInTheDocument();
    expect(screen.getByText('10 answered questions')).toBeInTheDocument();
    // Latest score, answer accuracy and the trend row all show 75%.
    expect(screen.getAllByText('75%').length).toBe(3);
    expect(screen.getByText('Answer accuracy')).toBeInTheDocument();
    expect(screen.getByText('Improving')).toBeInTheDocument();
    expect(screen.getByText('+12.5 points vs previous attempt')).toBeInTheDocument();
    expect(screen.getByText('7 correct · 3 incorrect · 1 needs review')).toBeInTheDocument();
    expect(
      screen.getByText('1 attempt is in progress and not counted in scores until submitted.'),
    ).toBeInTheDocument();
    expect(screen.getByText("Where there isn't enough data yet")).toBeInTheDocument();
    expect(
      screen.getByText('Question-type analysis needs at least 3 graded answers per type.'),
    ).toBeInTheDocument();

    const strengths = screen.getByRole('list', { name: 'Strongest topics' });
    expect(within(strengths).getByText('Operating Systems')).toBeInTheDocument();
    expect(within(strengths).getByText('Strength')).toBeInTheDocument();
    expect(within(strengths).getByText('Accuracy across 6 graded answers')).toBeInTheDocument();
    expect(
      within(strengths).getByRole('progressbar', { name: 'Operating Systems accuracy' }),
    ).toHaveAttribute('aria-valuenow', '83');
    expect(
      within(strengths).getByText('83% accuracy across 6 graded answers from 2 assessments.'),
    ).toBeInTheDocument();

    const focus = screen.getByRole('list', { name: 'Topics to revisit' });
    expect(within(focus).getByText('Deadlock')).toBeInTheDocument();
    expect(within(focus).getByText('Needs improvement')).toBeInTheDocument();
    expect(within(focus).getByText('2 correct · 2 incorrect')).toBeInTheDocument();
    expect(
      within(focus).getByRole('progressbar', { name: 'Deadlock accuracy' }),
    ).toHaveAttribute('aria-valuenow', '50');

    const mistakes = screen.getByRole('list', { name: 'Repeated mistakes' });
    expect(within(mistakes).getByText('Deadlock')).toBeInTheDocument();
    expect(within(mistakes).getByText('2 incorrect across 2 assessments')).toBeInTheDocument();
    expect(
      within(mistakes).getByText(/Accuracy: 50% · Question types: True \/ False, Multiple choice · Last missed/),
    ).toBeInTheDocument();

    const weakTypes = screen.getByRole('list', { name: 'Question types to practise' });
    expect(within(weakTypes).getByText('Multiple select')).toBeInTheDocument();
    expect(within(weakTypes).getByText('Needs improvement')).toBeInTheDocument();
    expect(within(weakTypes).getByText('50% accuracy · 2 correct, 2 incorrect')).toBeInTheDocument();
    expect(
      within(weakTypes).getByText('50% accuracy across 4 graded multiple-select answers.'),
    ).toBeInTheDocument();

    const trend = screen.getByRole('list', { name: 'Recent score trend' });
    expect(within(trend).getByText('Operating Systems Check-in')).toBeInTheDocument();
    expect(within(trend).getByText('75%')).toBeInTheDocument();
    expect(
      within(trend).getByRole('link', {
        name: 'View results for Operating Systems Check-in',
      }),
    ).toHaveAttribute('href', '/assessments/assessment-1/results/attempt-1');
  });

  it('does not visualise topic accuracy without enough graded answers', async () => {
    apiMocks.getLearningInsights.mockResolvedValue(
      makeInsights({
        strengths: [],
        focus_topics: [
          makeTopicInsight({
            topic: 'Deadlock',
            graded: 2,
            accuracy: 0.5,
            correct: 1,
            incorrect: 1,
            status: 'developing',
            evidence_note: 'Only 2 graded answers so far — not classified yet.',
          }),
        ],
        topics: [],
      }),
    );

    renderPage();

    expect(await screen.findByText('No topic strengths identified yet')).toBeInTheDocument();
    const focus = screen.getByRole('list', { name: 'Topics to revisit' });
    expect(within(focus).getByText('Only 2 graded answers so far — not classified yet.')).toBeInTheDocument();
    expect(
      within(focus).queryByRole('progressbar', { name: 'Deadlock accuracy' }),
    ).not.toBeInTheDocument();
    expect(
      within(focus).getByText(
        /2 graded answers so far — not enough to visualise accuracy for this topic\./,
      ),
    ).toBeInTheDocument();
  });

  it('shows recommendation cards with grounded evidence and links', async () => {
    const recommendation = makeRecommendation();
    apiMocks.getLearningInsights.mockResolvedValue(
      makeInsights({ recommendations: [recommendation] }),
    );

    renderPage();

    const heading = await screen.findByRole('heading', { name: 'Recommended next steps' });
    expect(heading).toBeInTheDocument();
    const card = screen.getByRole('article', {
      name: 'Revisit repeated mistakes in Deadlock',
    });
    expect(within(card).getByText('Revisit mistakes')).toBeInTheDocument();
    expect(within(card).getByText('High priority')).toBeInTheDocument();
    expect(within(card).getByText('Deadlock')).toBeInTheDocument();
    expect(within(card).getByText(recommendation.what)).toBeInTheDocument();
    expect(within(card).getByText(recommendation.why)).toBeInTheDocument();
    const evidence = within(card).getByRole('list', {
      name: 'Signals for Revisit repeated mistakes in Deadlock',
    });
    expect(
      within(evidence).getByText('Incorrect answers:'),
    ).toBeInTheDocument();
    expect(within(evidence).getByText('2 across 2 assessments')).toBeInTheDocument();
    expect(within(evidence).getByText('Accuracy:')).toBeInTheDocument();
    expect(within(evidence).getByText('50%')).toBeInTheDocument();
    expect(
      within(card).getByRole('link', {
        name: 'Practise this topic: Revisit repeated mistakes in Deadlock',
      }),
    ).toHaveAttribute('href', '/assessments?topic=Deadlock');
  });

  it('shows an honest insufficient-data state with no assessment data', async () => {
    apiMocks.getLearningInsights.mockResolvedValue(
      makeInsights({
        has_assessment_data: false,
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
        topics: [],
        strengths: [],
        focus_topics: [],
        repeated_mistakes: [],
        weak_question_types: [],
        trend_points: [],
        recommendations: [],
        insufficient_data: ['Question-type analysis needs more graded answers.'],
      }),
    );

    renderPage();

    expect(await screen.findByText('No assessment insights yet')).toBeInTheDocument();
    expect(
      screen.getByText(/Topic strengths, topics to revisit, repeated mistakes and trend analysis appear after you submit a real assessment/),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole('heading', { name: 'Overall assessment performance' }),
    ).not.toBeInTheDocument();
    expect(screen.getByText('No recommendations yet')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Take an assessment' })).toHaveAttribute(
      'href',
      '/assessments',
    );
  });

  it('renders empty sections for categories without enough evidence and no recommendations', async () => {
    apiMocks.getLearningInsights.mockResolvedValue(
      makeInsights({
        strengths: [],
        focus_topics: [],
        repeated_mistakes: [],
        weak_question_types: [],
        trend_points: [],
        recommendations: [],
        topics: [],
        insufficient_data: [],
      }),
    );

    renderPage();

    expect(
      await screen.findByRole('heading', { name: 'Overall assessment performance' }),
    ).toBeInTheDocument();
    expect(screen.getByText('No topic strengths identified yet')).toBeInTheDocument();
    expect(screen.getByText('No topics flagged for improvement')).toBeInTheDocument();
    expect(screen.getByText('No repeated mistakes detected')).toBeInTheDocument();
    expect(screen.getByText('No weak question types identified')).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Recent score trend' })).not.toBeInTheDocument();
    expect(screen.getByText('No recommendations yet')).toBeInTheDocument();
    expect(
      screen.queryByText("Where there isn't enough data yet"),
    ).not.toBeInTheDocument();
  });

  it('retries a failed study plan request', async () => {
    const user = userEvent.setup();
    apiMocks.getStudyPlan
      .mockRejectedValueOnce(
        new ApiError('Plan service is temporarily unavailable.', {
          status: 400,
          code: 'bad_request',
        }),
      )
      .mockResolvedValueOnce(makeStudyPlanResponse());

    renderPage();

    expect(
      await screen.findByText("We couldn't load your study plan"),
    ).toBeInTheDocument();
    expect(screen.getByText('Plan service is temporarily unavailable.')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(
      await screen.findByRole('list', { name: 'Weekly study plan tasks' }),
    ).toBeInTheDocument();
    expect(apiMocks.getStudyPlan).toHaveBeenCalledTimes(2);
  });

  it('retries a failed insights request and hides recommendations until it succeeds', async () => {
    const user = userEvent.setup();
    apiMocks.getLearningInsights
      .mockRejectedValueOnce(
        new ApiError('Insights service is temporarily unavailable.', {
          status: 400,
          code: 'bad_request',
        }),
      )
      .mockResolvedValueOnce(makeInsights());

    renderPage();

    expect(
      await screen.findByText("We couldn't load your learning insights"),
    ).toBeInTheDocument();
    expect(screen.getByText('Insights service is temporarily unavailable.')).toBeInTheDocument();
    expect(
      screen.queryByRole('heading', { name: 'Recommended next steps' }),
    ).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(
      await screen.findByRole('heading', { name: 'Overall assessment performance' }),
    ).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Recommended next steps' })).toBeInTheDocument();
  });

  it('shows an empty task state when a generated plan has no items', async () => {
    apiMocks.getStudyPlan.mockResolvedValue(
      makeStudyPlanResponse({
        plan: makeStudyPlan({
          items: [],
          completed_count: 0,
          total_count: 0,
          completion_percent: 0,
        }),
      }),
    );

    renderPage();
    expect(await screen.findByText('This plan has no tasks')).toBeInTheDocument();
    expect(
      screen.getByText('0 of 0 tasks completed'),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('progressbar', { name: 'Weekly study plan completion' }),
    ).toHaveAttribute('aria-valuenow', '0');
  });
});
