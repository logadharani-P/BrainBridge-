import type {
  AchievementOut,
  AssessmentDashboardOut,
  AssessmentDetailOut,
  AssessmentOut,
  AssessmentQuestionPublicOut,
  AttemptAnswerReviewOut,
  AttemptHistoryItemOut,
  AttemptHistoryOut,
  AttemptResultOut,
  AttemptRewardOut,
  AttemptTakeOut,
  DashboardInsightsOut,
  DashboardResponse,
  GamificationActivityListOut,
  GamificationDashboardOut,
  GamificationSummaryOut,
  LearningActivityOut,
  LearningInsightsOut,
  LevelInfoOut,
  OverallPerformanceOut,
  Profile,
  RecommendationOut,
  SourceReferenceOut,
  StudyPlanItemOut,
  StudyPlanOut,
  StudyPlanResponse,
  TopicInsightOut,
  TopicPerformanceOut,
  XpHistoryOut,
  XpTransactionOut,
} from '@/types/api';

export function makeProfile(overrides: Partial<Profile> = {}): Profile {
  return {
    id: 'profile-1',
    email: 'meera@example.edu',
    full_name: 'Meera Raman',
    academic_level: 'undergraduate',
    programme: 'Computer Science and Engineering',
    current_year: 2,
    current_semester: 4,
    preferred_language: 'en',
    learning_style: 'visual',
    onboarding_completed: true,
    created_at: '2026-12-01T10:00:00Z',
    updated_at: '2026-12-01T10:00:00Z',
    interests: [
      {
        id: 'interest-1',
        category: 'Programming',
        created_at: '2026-12-01T10:00:00Z',
      },
    ],
    ...overrides,
  };
}

export function makeLevelInfo(overrides: Partial<LevelInfoOut> = {}): LevelInfoOut {
  return {
    level: 2,
    title: 'Focused Learner',
    total_xp: 145,
    current_level_xp: 45,
    next_level_xp: 250,
    xp_to_next_level: 105,
    progress_percent: 30,
    is_max_level: false,
    ...overrides,
  };
}

export function makeGamificationSummary(
  overrides: Partial<GamificationSummaryOut> = {},
): GamificationSummaryOut {
  return {
    total_xp: 145,
    level: makeLevelInfo(),
    current_streak: 3,
    best_streak: 5,
    last_activity_date: '2026-12-20',
    active_today: true,
    badges_earned: 1,
    badges_total: 3,
    ...overrides,
  };
}

export function makeAchievement(
  overrides: Partial<AchievementOut> = {},
): AchievementOut {
  return {
    id: 'first_assessment',
    name: 'First Assessment',
    description: 'Complete and submit your first assessment.',
    icon: 'clipboard-check',
    condition_type: 'assessments_completed',
    condition_value: 1,
    earned: true,
    unlocked_at: '2026-12-18T09:30:00Z',
    progress_current: 1,
    progress_target: 1,
    progress_percent: 100,
    ...overrides,
  };
}

export function makeXpTransaction(
  overrides: Partial<XpTransactionOut> = {},
): XpTransactionOut {
  return {
    id: 'xp-1',
    amount: 40,
    event_type: 'assessment_completed',
    source_type: 'assessment_attempt',
    source_id: 'attempt-1',
    description: 'Completed an assessment',
    created_at: '2026-12-20T09:30:00Z',
    ...overrides,
  };
}

export function makeLearningActivity(
  overrides: Partial<LearningActivityOut> = {},
): LearningActivityOut {
  return {
    id: 'activity-1',
    activity_type: 'assessment_submitted',
    activity_date: '2026-12-20',
    occurred_at: '2026-12-20T09:30:00Z',
    reference_type: 'assessment_attempt',
    reference_id: 'attempt-1',
    description: 'Submitted an assessment',
    ...overrides,
  };
}

export function makeGamificationDashboard(
  overrides: Partial<GamificationDashboardOut> = {},
): GamificationDashboardOut {
  return {
    summary: makeGamificationSummary(),
    achievements: [
      makeAchievement(),
      makeAchievement({
        id: 'five_assessments',
        name: 'Five Assessments Completed',
        description: 'Complete and submit five assessments.',
        icon: 'layers',
        condition_type: 'assessments_completed',
        condition_value: 5,
        earned: false,
        unlocked_at: null,
        progress_current: 2,
        progress_target: 5,
        progress_percent: 40,
      }),
      makeAchievement({
        id: 'topic_mastery',
        name: 'Topic Mastery',
        description:
          'Answer at least three graded questions in one topic with 80% or higher accuracy.',
        icon: 'target',
        condition_type: 'mastered_topics',
        condition_value: 1,
        earned: false,
        unlocked_at: null,
        progress_current: 0,
        progress_target: 1,
        progress_percent: 0,
      }),
    ],
    xp_rules: [
      {
        event_type: 'assessment_completed',
        label: 'Complete and submit an assessment',
        amount: 20,
      },
      {
        event_type: 'correct_answer',
        label: 'Each correctly answered question',
        amount: 5,
      },
      {
        event_type: 'perfect_score',
        label: 'Score 100% on an assessment',
        amount: 20,
      },
    ],
    recent_xp: [makeXpTransaction()],
    recent_activities: [makeLearningActivity()],
    stats: {
      assessments_completed: 2,
      total_answered: 8,
      total_correct: 6,
      accuracy: 0.75,
    },
    streak_note:
      'Streaks use UTC calendar days. Multiple verified activities on the same day count once.',
    generated_at: '2026-12-21T10:00:00Z',
    ...overrides,
  };
}

export function makeXpHistory(
  items: XpTransactionOut[],
  overrides: Partial<Omit<XpHistoryOut, 'items'>> = {},
): XpHistoryOut {
  return {
    items,
    total: overrides.total ?? items.length,
    limit: overrides.limit ?? 10,
    offset: overrides.offset ?? 0,
  };
}

export function makeActivityList(
  items: LearningActivityOut[],
  overrides: Partial<Omit<GamificationActivityListOut, 'items'>> = {},
): GamificationActivityListOut {
  return {
    items,
    total: overrides.total ?? items.length,
    limit: overrides.limit ?? 10,
    offset: overrides.offset ?? 0,
  };
}

export function makeSourceReference(
  overrides: Partial<SourceReferenceOut> = {},
): SourceReferenceOut {
  return {
    document_id: 'doc-1',
    filename: 'Operating Systems Notes.pdf',
    page_number: 12,
    slide_number: null,
    label: 'Page 12',
    excerpt: 'Deadlock requires mutual exclusion, hold and wait, no preemption and circular wait.',
    ...overrides,
  };
}

export function makeQuestionPublic(
  overrides: Partial<AssessmentQuestionPublicOut> = {},
): AssessmentQuestionPublicOut {
  return {
    id: 'q1',
    position: 0,
    question_type: 'mcq',
    prompt: 'Which of these is a necessary condition for deadlock?',
    options: ['Mutual exclusion', 'Paging', 'Caching', 'Compression'],
    topic: 'Operating Systems',
    difficulty: 'medium',
    points: 1,
    source_reference: makeSourceReference(),
    ...overrides,
  };
}

export function makeAssessment(overrides: Partial<AssessmentOut> = {}): AssessmentOut {
  return {
    id: 'assessment-1',
    title: 'Operating Systems Check-in',
    description: 'Medium 4-question assessment.',
    instructions:
      'Answer each question at your own pace. Submit to see your score and explanations.',
    source_type: 'document',
    document_id: 'doc-1',
    document_filename: 'Operating Systems Notes.pdf',
    programme: 'Computer Science and Engineering',
    topics: ['Operating Systems', 'Deadlock'],
    difficulty: 'medium',
    language: 'en',
    question_count: 4,
    provider: 'gemini',
    model: 'gemini-2.5-flash',
    created_at: '2026-12-19T10:00:00Z',
    updated_at: '2026-12-19T10:00:00Z',
    ...overrides,
  };
}

export function makeAttemptQuestions(): AssessmentQuestionPublicOut[] {
  return [
    makeQuestionPublic(),
    makeQuestionPublic({
      id: 'q2',
      position: 1,
      question_type: 'multiple_select',
      prompt: 'Select the conditions that must all hold for deadlock.',
      options: [
        'Mutual exclusion',
        'Hold and wait',
        'No preemption',
        'Cache locality',
      ],
      topic: 'Operating Systems',
    }),
    makeQuestionPublic({
      id: 'q3',
      position: 2,
      question_type: 'true_false',
      prompt: 'Every deadlock can be prevented by adding more memory.',
      options: ['True', 'False'],
      topic: 'Deadlock',
      source_reference: null,
    }),
    makeQuestionPublic({
      id: 'q4',
      position: 3,
      question_type: 'short_answer',
      prompt: 'Name the graph used to detect deadlocks.',
      options: null,
      topic: 'Deadlock',
      source_reference: null,
    }),
  ];
}

export function makeAssessmentDetail(
  overrides: Partial<AssessmentDetailOut> = {},
): AssessmentDetailOut {
  return {
    ...makeAssessment(),
    questions: makeAttemptQuestions(),
    ...overrides,
  };
}

export function makeAttemptTake(overrides: Partial<AttemptTakeOut> = {}): AttemptTakeOut {
  const assessment = makeAssessment();
  return {
    id: 'attempt-1',
    assessment_id: assessment.id,
    status: 'in_progress',
    started_at: '2026-12-21T09:00:00Z',
    submitted_at: null,
    total_questions: 4,
    title: assessment.title,
    instructions: assessment.instructions,
    difficulty: assessment.difficulty,
    topics: assessment.topics,
    source_type: assessment.source_type,
    document_filename: assessment.document_filename,
    questions: makeAttemptQuestions(),
    ...overrides,
  };
}

export function makeTopicPerformance(
  overrides: Partial<TopicPerformanceOut> = {},
): TopicPerformanceOut {
  return {
    topic: 'Operating Systems',
    total_questions: 4,
    answered: 4,
    correct: 3,
    incorrect: 1,
    needs_review: 0,
    unanswered: 0,
    graded: 4,
    accuracy: 0.75,
    ...overrides,
  };
}

export function makeAttemptReward(
  overrides: Partial<AttemptRewardOut> = {},
): AttemptRewardOut {
  return {
    xp_awarded: 75,
    total_xp: 145,
    previous_level: 1,
    level: 2,
    level_title: 'Focused Learner',
    leveled_up: true,
    new_achievements: [
      {
        id: 'first_assessment',
        name: 'First Assessment',
        description: 'Complete and submit your first assessment.',
        icon: 'clipboard-check',
      },
    ],
    ...overrides,
  };
}

export function makeAnswerReview(
  overrides: Partial<AttemptAnswerReviewOut> = {},
): AttemptAnswerReviewOut {
  return {
    question_id: 'q1',
    position: 1,
    question_type: 'mcq',
    prompt: 'Which of these is a necessary condition for deadlock?',
    options: ['Mutual exclusion', 'Paging', 'Caching', 'Compression'],
    topic: 'Operating Systems',
    points: 1,
    submitted_answer: 'Mutual exclusion',
    grading_status: 'correct',
    is_correct: true,
    awarded_points: 1,
    grading_method: 'auto',
    correct_answer: 'Mutual exclusion',
    explanation: 'Mutual exclusion is one of the four Coffman conditions for deadlock.',
    feedback: null,
    source_reference: makeSourceReference(),
    ...overrides,
  };
}

export function makeAttemptResult(
  overrides: Partial<AttemptResultOut> = {},
): AttemptResultOut {
  return {
    attempt_id: 'attempt-1',
    assessment_id: 'assessment-1',
    assessment_title: 'Operating Systems Check-in',
    title: 'Operating Systems Check-in',
    source_type: 'document',
    topics: ['Operating Systems', 'Deadlock'],
    status: 'submitted',
    started_at: '2026-12-21T09:00:00Z',
    submitted_at: '2026-12-21T09:06:30Z',
    completion_time_seconds: 390,
    total_questions: 4,
    answered_count: 4,
    correct_count: 3,
    incorrect_count: 1,
    unanswered_count: 0,
    needs_review_count: 0,
    score_points: 3,
    max_points: 4,
    percentage: 75,
    topic_performance: [makeTopicPerformance()],
    answers: [
      makeAnswerReview(),
      makeAnswerReview({
        question_id: 'q2',
        position: 2,
        question_type: 'multiple_select',
        prompt: 'Select the conditions that must all hold for deadlock.',
        submitted_answer: ['Mutual exclusion', 'Hold and wait', 'No preemption'],
        correct_answer: ['Mutual exclusion', 'Hold and wait', 'No preemption'],
      }),
      makeAnswerReview({
        question_id: 'q3',
        position: 3,
        question_type: 'true_false',
        prompt: 'Every deadlock can be prevented by adding more memory.',
        options: ['True', 'False'],
        topic: 'Deadlock',
        submitted_answer: 'True',
        grading_status: 'incorrect',
        is_correct: false,
        awarded_points: 0,
        correct_answer: 'False',
        explanation:
          'Adding memory does not remove the four Coffman conditions required for deadlock.',
        source_reference: null,
      }),
      makeAnswerReview({
        question_id: 'q4',
        position: 4,
        question_type: 'short_answer',
        prompt: 'Name the graph used to detect deadlocks.',
        options: null,
        topic: 'Deadlock',
        submitted_answer: 'Wait-for graph',
        correct_answer: 'Wait-for graph',
        explanation: 'A wait-for graph tracks which processes wait on which resources.',
        source_reference: null,
      }),
    ],
    gamification: makeAttemptReward(),
    ...overrides,
  };
}

export function makeAttemptHistoryItem(
  overrides: Partial<AttemptHistoryItemOut> = {},
): AttemptHistoryItemOut {
  return {
    attempt_id: 'attempt-1',
    assessment_id: 'assessment-1',
    assessment_title: 'Operating Systems Check-in',
    source_type: 'document',
    difficulty: 'medium',
    topics: ['Operating Systems', 'Deadlock'],
    status: 'submitted',
    question_count: 4,
    answered_count: 4,
    correct_count: 3,
    incorrect_count: 1,
    needs_review_count: 0,
    score_points: 3,
    max_points: 4,
    percentage: 75,
    started_at: '2026-12-21T09:00:00Z',
    submitted_at: '2026-12-21T09:06:30Z',
    completion_time_seconds: 390,
    xp_awarded: 75,
    ...overrides,
  };
}

export function makeAttemptHistory(
  items: AttemptHistoryItemOut[],
  overrides: Partial<Omit<AttemptHistoryOut, 'items'>> = {},
): AttemptHistoryOut {
  return {
    items,
    total: overrides.total ?? items.length,
    limit: overrides.limit ?? 10,
    offset: overrides.offset ?? 0,
  };
}

export function makeAssessmentDashboard(
  overrides: Partial<AssessmentDashboardOut> = {},
): AssessmentDashboardOut {
  return {
    stats: {
      total_assessments: 2,
      total_attempts: 2,
      completed_attempts: 2,
      in_progress_attempts: 0,
      average_percentage: 72.5,
      best_percentage: 80,
      total_questions_answered: 8,
      total_correct: 6,
      needs_review_count: 0,
    },
    recommended_topics: ['Deadlock', 'Memory Management'],
    ready_documents: [
      {
        id: 'doc-1',
        filename: 'Operating Systems Notes.pdf',
        file_type: 'pdf',
        page_count: 42,
        slide_count: null,
        created_at: '2026-12-15T10:00:00Z',
      },
    ],
    recent_attempts: [makeAttemptHistoryItem()],
    in_progress_attempts: [],
    can_generate: true,
    ai_configured: true,
    insights_note:
      'Topic-level performance requires graded answers and is shown only when enough evidence exists.',
    ...overrides,
  };
}

export function makeTopicInsight(
  overrides: Partial<TopicInsightOut> = {},
): TopicInsightOut {
  return {
    topic: 'Operating Systems',
    total_questions: 6,
    answered: 6,
    correct: 5,
    incorrect: 1,
    needs_review: 0,
    unanswered: 0,
    graded: 6,
    accuracy: 0.8333,
    assessments_count: 2,
    status: 'strength',
    evidence_note: '83% accuracy across 6 graded answers from 2 assessments.',
    ...overrides,
  };
}

export function makeOverall(
  overrides: Partial<OverallPerformanceOut> = {},
): OverallPerformanceOut {
  return {
    total_attempts: 2,
    completed_attempts: 2,
    in_progress_attempts: 0,
    average_percentage: 72.5,
    best_percentage: 80,
    latest_percentage: 75,
    total_answered: 8,
    total_correct: 6,
    total_incorrect: 2,
    total_needs_review: 0,
    accuracy: 0.75,
    trend: 'improving',
    trend_delta_points: 12.5,
    ...overrides,
  };
}

export function makeRecommendation(
  overrides: Partial<RecommendationOut> = {},
): RecommendationOut {
  return {
    id: 'revisit-deadlock',
    kind: 'revisit_mistakes',
    title: 'Revisit repeated mistakes in Deadlock',
    what: 'Practise a short Deadlock assessment focused on the conditions you missed.',
    why: 'You missed 2 Deadlock questions across 2 assessments, with 50% accuracy.',
    evidence: [
      { label: 'Incorrect answers', value: '2 across 2 assessments' },
      { label: 'Accuracy', value: '50%' },
    ],
    action_label: 'Practise this topic',
    action_route: '/assessments?topic=Deadlock',
    topic: 'Deadlock',
    priority: 'high',
    ...overrides,
  };
}

export function makeInsights(
  overrides: Partial<LearningInsightsOut> = {},
): LearningInsightsOut {
  const strengths = overrides.strengths ?? [makeTopicInsight()];
  const focus = overrides.focus_topics ?? [
    makeTopicInsight({
      topic: 'Deadlock',
      correct: 2,
      incorrect: 2,
      accuracy: 0.5,
      status: 'needs_improvement',
      evidence_note: '50% accuracy across 4 graded answers from 2 assessments.',
    }),
  ];
  return {
    overall: makeOverall(),
    topics: [...strengths, ...focus],
    strengths,
    focus_topics: focus,
    repeated_mistakes: [
      {
        topic: 'Deadlock',
        incorrect_count: 2,
        assessments_count: 2,
        accuracy: 0.5,
        question_types: ['true_false', 'mcq'],
        last_missed_at: '2026-12-20T09:30:00Z',
      },
    ],
    weak_question_types: [
      {
        question_type: 'multiple_select',
        answered: 4,
        correct: 2,
        incorrect: 2,
        needs_review: 0,
        accuracy: 0.5,
        status: 'needs_improvement',
        evidence_note: '50% accuracy across 4 graded multiple-select answers.',
      },
    ],
    trend_points: [
      {
        attempt_id: 'attempt-1',
        assessment_id: 'assessment-1',
        assessment_title: 'Operating Systems Check-in',
        percentage: 75,
        submitted_at: '2026-12-20T09:30:00Z',
      },
    ],
    recommendations: [makeRecommendation()],
    insufficient_data: [],
    has_assessment_data: true,
    generated_at: '2026-12-21T10:00:00Z',
    ...overrides,
  };
}

export function makeStudyPlanItem(
  overrides: Partial<StudyPlanItemOut> = {},
): StudyPlanItemOut {
  return {
    id: 'plan-item-1',
    position: 0,
    title: 'Revisit repeated mistakes in Deadlock',
    reason: '2 incorrect answers across 2 assessments (50% accuracy).',
    topic: 'Deadlock',
    activity_type: 'assessment',
    priority: 'high',
    target_type: 'assessment_topic',
    target_id: null,
    target_label: null,
    completion_rule: 'assessment_completed_on_topic',
    can_mark_complete: true,
    completed: false,
    completed_at: null,
    completion_reference_id: null,
    ...overrides,
  };
}

export function makeStudyPlan(overrides: Partial<StudyPlanOut> = {}): StudyPlanOut {
  return {
    id: 'plan-1',
    week_start: '2026-12-21',
    week_end: '2026-12-27',
    signals: { completed_attempts: 2, focus_topics: ['Deadlock'] },
    items: [makeStudyPlanItem()],
    completed_count: 0,
    total_count: 1,
    completion_percent: 0,
    created_at: '2026-12-21T08:00:00Z',
    updated_at: '2026-12-21T08:00:00Z',
    ...overrides,
  };
}

export function makeStudyPlanResponse(
  overrides: Partial<StudyPlanResponse> = {},
): StudyPlanResponse {
  return {
    plan: makeStudyPlan(),
    week_start: '2026-12-21',
    week_end: '2026-12-27',
    can_generate: false,
    note: 'This plan was created from your real activity at the start of the week. The weekly workload is intentionally light and does not guarantee score improvement.',
    ...overrides,
  };
}

export function makeDashboardInsights(
  overrides: Partial<DashboardInsightsOut> = {},
): DashboardInsightsOut {
  return {
    overall: makeOverall(),
    strongest_topics: [makeTopicInsight()],
    topics_to_revisit: [
      makeTopicInsight({
        topic: 'Deadlock',
        correct: 2,
        incorrect: 2,
        accuracy: 0.5,
        status: 'needs_improvement',
        evidence_note: '50% accuracy across 4 graded answers from 2 assessments.',
      }),
    ],
    repeated_mistakes_count: 1,
    suggested_next_activity: makeRecommendation(),
    recent_attempts: [
      {
        attempt_id: 'attempt-1',
        assessment_id: 'assessment-1',
        assessment_title: 'Operating Systems Check-in',
        status: 'submitted',
        percentage: 75,
        submitted_at: '2026-12-20T09:30:00Z',
      },
    ],
    insufficient_data: [],
    ...overrides,
  };
}

export function makeDashboardResponse(
  overrides: Partial<DashboardResponse> = {},
): DashboardResponse {
  return {
    profile: makeProfile(),
    metrics: {
      profile_completeness: 100,
      interests_count: 1,
      member_since_days: 20,
    },
    gamification: makeGamificationSummary(),
    insights: makeDashboardInsights(),
    ...overrides,
  };
}
