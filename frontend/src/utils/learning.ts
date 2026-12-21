import { ApiError } from '@/services/api';
import type {
  AnswerValue,
  AssessmentDifficulty,
  AssessmentQuestionType,
  AssessmentSourceType,
  AttemptStatus,
  GradingMethod,
  GradingStatus,
  PlanActivityType,
  PlanPriority,
  RecommendationKind,
  TopicStatus,
  TrendLabel,
} from '@/types/api';

export const QUESTION_TYPE_LABELS: Record<AssessmentQuestionType, string> = {
  mcq: 'Multiple choice',
  multiple_select: 'Multiple select',
  true_false: 'True / False',
  short_answer: 'Short answer',
};

export const QUESTION_TYPE_OPTIONS: readonly {
  value: AssessmentQuestionType;
  label: string;
}[] = (
  ['mcq', 'multiple_select', 'true_false', 'short_answer'] as const
).map((value) => ({ value, label: QUESTION_TYPE_LABELS[value] }));

export const DIFFICULTY_LABELS: Record<AssessmentDifficulty, string> = {
  easy: 'Easy',
  medium: 'Medium',
  hard: 'Hard',
};

export const DIFFICULTY_OPTIONS: readonly {
  value: AssessmentDifficulty;
  label: string;
}[] = (
  ['easy', 'medium', 'hard'] as const
).map((value) => ({ value, label: DIFFICULTY_LABELS[value] }));

export const SOURCE_TYPE_LABELS: Record<AssessmentSourceType, string> = {
  ai: 'AI-generated',
  document: 'From study document',
};

export const GRADING_STATUS_LABELS: Record<GradingStatus, string> = {
  correct: 'Correct',
  incorrect: 'Incorrect',
  unanswered: 'Unanswered',
  needs_review: 'Needs review',
};

export const GRADING_STATUS_TONES: Record<
  GradingStatus,
  'success' | 'danger' | 'neutral' | 'warning'
> = {
  correct: 'success',
  incorrect: 'danger',
  unanswered: 'neutral',
  needs_review: 'warning',
};

export const GRADING_METHOD_LABELS: Record<GradingMethod, string> = {
  auto: 'Auto-graded',
  ai: 'AI-evaluated',
  review: 'Flagged for review',
  none: 'Not answered',
};

export const ATTEMPT_STATUS_LABELS: Record<AttemptStatus, string> = {
  in_progress: 'In progress',
  submitted: 'Submitted',
};

export const TOPIC_STATUS_LABELS: Record<TopicStatus, string> = {
  strength: 'Strength',
  developing: 'Developing',
  needs_improvement: 'Needs improvement',
};

export const TOPIC_STATUS_TONES: Record<
  TopicStatus,
  'success' | 'neutral' | 'warning'
> = {
  strength: 'success',
  developing: 'neutral',
  needs_improvement: 'warning',
};

export const TREND_LABELS: Record<TrendLabel, string> = {
  improving: 'Improving',
  stable: 'Stable',
  declining: 'Declining',
  not_enough_data: 'Not enough data',
};

export const RECOMMENDATION_KIND_LABELS: Record<RecommendationKind, string> = {
  revisit_mistakes: 'Revisit mistakes',
  practice_weak_topic: 'Practise weak topic',
  review_material: 'Review material',
  try_assessment: 'Try an assessment',
  explore_resource: 'Explore a resource',
  continue_routine: 'Continue routine',
  resume_attempt: 'Resume attempt',
};

export const PLAN_PRIORITY_LABELS: Record<PlanPriority, string> = {
  high: 'High priority',
  medium: 'Medium priority',
  low: 'Low priority',
};

export const PLAN_PRIORITY_TONES: Record<
  PlanPriority,
  'danger' | 'warning' | 'neutral'
> = {
  high: 'danger',
  medium: 'warning',
  low: 'neutral',
};

export const PLAN_ACTIVITY_LABELS: Record<PlanActivityType, string> = {
  assessment: 'Assessment',
  review: 'Review',
  resource: 'Resource',
};

/** Assessment percentages are stored as 0..100. */
export function formatPercentage(
  value: number | null | undefined,
  fallback = 'Not scored yet',
): string {
  if (value == null || Number.isNaN(value)) return fallback;
  const rounded = Math.round(value * 100) / 100;
  return `${Number.isInteger(rounded) ? rounded : rounded.toFixed(2)}%`;
}

/** Accuracy values are stored as 0..1. */
export function formatAccuracy(
  value: number | null | undefined,
  fallback = 'Not enough graded answers',
): string {
  if (value == null || Number.isNaN(value)) return fallback;
  return `${Math.round(value * 100)}%`;
}

export function formatAnswer(answer: AnswerValue | undefined): string {
  if (answer == null) return 'No answer';
  if (Array.isArray(answer)) return answer.length > 0 ? answer.join(', ') : 'No answer';
  return answer.trim() ? answer : 'No answer';
}

export function formatCompletionTime(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds) || seconds < 0) {
    return 'Not recorded';
  }
  const total = Math.floor(seconds);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  if (hours > 0) return `${hours}h ${minutes}m`;
  if (minutes > 0) return `${minutes}m ${secs}s`;
  return `${secs}s`;
}

export function formatUtcDate(value: string): string {
  if (!value) return 'Not recorded';
  const date = new Date(`${value}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString(undefined, {
    timeZone: 'UTC',
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  });
}

export function formatXp(amount: number): string {
  const sign = amount > 0 ? '+' : '';
  return `${sign}${amount.toLocaleString()} XP`;
}

export function eventTypeLabel(eventType: string): string {
  const cleaned = eventType.replace(/[_-]+/g, ' ').trim();
  if (!cleaned) return 'XP activity';
  return cleaned.charAt(0).toUpperCase() + cleaned.slice(1);
}

export function learningErrorMessage(
  error: unknown,
  fallback = 'Something went wrong. Please try again.',
): string {
  if (error instanceof ApiError) {
    if (error.status === 401) {
      return 'Your session has expired. Sign in again to continue.';
    }
    return error.message || fallback;
  }
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

export function learningErrorTitle(error: unknown, fallback: string): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return 'Your session has expired';
    if (error.status === 429) return 'Too many requests';
    if (error.code === 'ai_provider_unavailable') return 'AI service unavailable';
    if (error.code === 'verified_activity_required') {
      return 'Verified activity required';
    }
    if (error.code === 'plan_completion_not_supported') {
      return 'This task cannot be marked complete';
    }
    if (error.status === 404) return fallback;
  }
  return fallback;
}
