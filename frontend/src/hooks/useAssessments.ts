import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';

import { useAuth } from '@/context/AuthContext';
import { ApiError, api } from '@/services/api';
import type {
  AssessmentGenerateRequest,
  AttemptStatus,
  AttemptSubmitAnswer,
} from '@/types/api';

export function assessmentRetry(failureCount: number, error: unknown): boolean {
  if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
    return false;
  }
  return failureCount < 1;
}

export function assessmentKeys(userId: string | null) {
  return {
    root: ['assessments', userId] as const,
    dashboard: ['assessments', userId, 'dashboard'] as const,
    list: (limit: number, offset: number) =>
      ['assessments', userId, 'list', limit, offset] as const,
    history: (
      status: AttemptStatus | 'all',
      assessmentId: string | null,
      limit: number,
      offset: number,
    ) =>
      [
        'assessments',
        userId,
        'history',
        status,
        assessmentId ?? 'all',
        limit,
        offset,
      ] as const,
    detail: (assessmentId: string) =>
      ['assessments', userId, 'detail', assessmentId] as const,
    results: (assessmentId: string, attemptId: string) =>
      ['assessments', userId, 'results', assessmentId, attemptId] as const,
  };
}

/** Invalidate every derived view after real assessment activity changes. */
export function invalidateLearningQueries(
  queryClient: ReturnType<typeof useQueryClient>,
  userId: string | null,
) {
  const keys: string[][] = [
    ['assessments', userId ?? 'anonymous'],
    ['gamification', userId ?? 'anonymous'],
    ['learning', userId ?? 'anonymous'],
    ['study-plan', userId ?? 'anonymous'],
    ['dashboard', userId ?? 'anonymous'],
  ];
  return Promise.all(keys.map((queryKey) => queryClient.invalidateQueries({ queryKey })));
}

export function useAssessmentDashboard() {
  const { session, userId } = useAuth();
  const token = session?.access_token;

  return useQuery({
    queryKey: assessmentKeys(userId).dashboard,
    queryFn: ({ signal }) => api.getAssessmentDashboard(token as string, signal),
    enabled: Boolean(token && userId),
    staleTime: 15_000,
    retry: assessmentRetry,
  });
}

export function useAssessments(limit = 20, offset = 0) {
  const { session, userId } = useAuth();
  const token = session?.access_token;

  return useQuery({
    queryKey: assessmentKeys(userId).list(limit, offset),
    queryFn: ({ signal }) =>
      api.listAssessments(token as string, { limit, offset }, signal),
    enabled: Boolean(token && userId),
    staleTime: 15_000,
    placeholderData: keepPreviousData,
    retry: assessmentRetry,
  });
}

export function useAttemptHistory(options: {
  status?: AttemptStatus | 'all';
  assessmentId?: string | null;
  limit?: number;
  offset?: number;
} = {}) {
  const { session, userId } = useAuth();
  const token = session?.access_token;
  const status = options.status ?? 'all';
  const assessmentId = options.assessmentId ?? null;
  const limit = options.limit ?? 10;
  const offset = options.offset ?? 0;

  return useQuery({
    queryKey: assessmentKeys(userId).history(status, assessmentId, limit, offset),
    queryFn: ({ signal }) =>
      api.listAttemptHistory(
        token as string,
        {
          status,
          assessment_id: assessmentId ?? undefined,
          limit,
          offset,
        },
        signal,
      ),
    enabled: Boolean(token && userId),
    staleTime: 10_000,
    placeholderData: keepPreviousData,
    retry: assessmentRetry,
  });
}

export function useAssessmentDetail(assessmentId: string | null) {
  const { session, userId } = useAuth();
  const token = session?.access_token;

  return useQuery({
    queryKey: assessmentKeys(userId).detail(assessmentId ?? ''),
    queryFn: ({ signal }) =>
      api.getAssessment(token as string, assessmentId as string, signal),
    enabled: Boolean(token && userId && assessmentId),
    staleTime: 30_000,
    retry: assessmentRetry,
  });
}

export function useAttemptTake(
  assessmentId: string | null,
  attemptId: string | null,
  enabled = true,
) {
  const { session, userId } = useAuth();
  const token = session?.access_token;

  return useQuery({
    queryKey: ['assessments', userId, 'attempt', assessmentId ?? '', attemptId ?? ''],
    queryFn: ({ signal }) =>
      api.getAssessmentAttempt(
        token as string,
        assessmentId as string,
        attemptId as string,
        signal,
      ),
    enabled: Boolean(
      token && userId && assessmentId && attemptId && enabled && attemptId !== 'new',
    ),
    staleTime: 0,
    retry: assessmentRetry,
  });
}

export function useAttemptResults(
  assessmentId: string | null,
  attemptId: string | null,
  enabled = true,
) {
  const { session, userId } = useAuth();
  const token = session?.access_token;

  return useQuery({
    queryKey: assessmentKeys(userId).results(
      assessmentId ?? '',
      attemptId ?? '',
    ),
    queryFn: ({ signal }) =>
      api.getAttemptResults(
        token as string,
        assessmentId as string,
        attemptId as string,
        signal,
      ),
    enabled: Boolean(token && userId && assessmentId && attemptId && enabled),
    staleTime: 30_000,
    retry: assessmentRetry,
  });
}

export function useGenerateAssessment() {
  const { session, userId } = useAuth();
  const token = session?.access_token;
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (payload: AssessmentGenerateRequest) =>
      api.generateAssessment(token as string, payload),
    onSuccess: async () => {
      await invalidateLearningQueries(queryClient, userId);
    },
  });
}

export function useStartAttempt() {
  const { session } = useAuth();
  const token = session?.access_token;

  return useMutation({
    mutationFn: (assessmentId: string) =>
      api.startAssessmentAttempt(token as string, assessmentId),
  });
}

export function useSubmitAttempt() {
  const { session, userId } = useAuth();
  const token = session?.access_token;
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (variables: {
      assessmentId: string;
      attemptId: string;
      answers: AttemptSubmitAnswer[];
      idempotencyKey?: string;
    }) =>
      api.submitAssessmentAttempt(
        token as string,
        variables.assessmentId,
        variables.attemptId,
        {
          answers: variables.answers,
          ...(variables.idempotencyKey
            ? { idempotency_key: variables.idempotencyKey }
            : {}),
        },
      ),
    onSuccess: async (result) => {
      queryClient.setQueryData(
        assessmentKeys(userId).results(result.assessment_id, result.attempt_id),
        result,
      );
      await invalidateLearningQueries(queryClient, userId);
    },
  });
}

export function useExplainMistake() {
  const { session } = useAuth();
  const token = session?.access_token;

  return useMutation({
    mutationFn: (variables: {
      assessmentId: string;
      attemptId: string;
      questionId: string;
    }) =>
      api.explainMistake(
        token as string,
        variables.assessmentId,
        variables.attemptId,
        variables.questionId,
      ),
  });
}
