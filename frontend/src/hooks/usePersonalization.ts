import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { useAuth } from '@/context/AuthContext';
import { ApiError, api } from '@/services/api';
import type { StudyPlanItemOut, StudyPlanResponse } from '@/types/api';

export function personalizationRetry(failureCount: number, error: unknown): boolean {
  if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
    return false;
  }
  return failureCount < 1;
}

export function personalizationKeys(userId: string | null) {
  return {
    root: ['learning', userId] as const,
    insights: ['learning', userId, 'insights'] as const,
    studyPlan: ['study-plan', userId] as const,
  };
}

export function useLearningInsights() {
  const { session, userId } = useAuth();
  const token = session?.access_token;

  return useQuery({
    queryKey: personalizationKeys(userId).insights,
    queryFn: ({ signal }) => api.getLearningInsights(token as string, signal),
    enabled: Boolean(token && userId),
    staleTime: 15_000,
    retry: personalizationRetry,
  });
}

export function useStudyPlan() {
  const { session, userId } = useAuth();
  const token = session?.access_token;

  return useQuery({
    queryKey: personalizationKeys(userId).studyPlan,
    queryFn: ({ signal }) => api.getStudyPlan(token as string, signal),
    enabled: Boolean(token && userId),
    staleTime: 15_000,
    retry: personalizationRetry,
  });
}

export function useGenerateStudyPlan() {
  const { session, userId } = useAuth();
  const token = session?.access_token;
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: () => api.generateStudyPlan(token as string),
    onSuccess: async (plan) => {
      const planKey = personalizationKeys(userId).studyPlan;
      queryClient.setQueryData<StudyPlanResponse>(planKey, (previous) => {
        const response: StudyPlanResponse = previous ?? {
          plan: null,
          week_start: plan.week_start,
          week_end: plan.week_end,
          can_generate: false,
          note: '',
        };
        return {
          ...response,
          plan,
          can_generate: false,
          note:
            response.note ||
            'This plan was created from your real activity. The weekly workload is intentionally light.',
        };
      });
      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: personalizationKeys(userId).insights,
        }),
        queryClient.invalidateQueries({
          queryKey: ['dashboard', userId],
        }),
      ]);
    },
  });
}

export function useCompleteStudyPlanItem() {
  const { session, userId } = useAuth();
  const token = session?.access_token;
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (itemId: string) =>
      api.completeStudyPlanItem(token as string, itemId),
    onSuccess: async (updated: StudyPlanItemOut) => {
      const planKey = personalizationKeys(userId).studyPlan;
      queryClient.setQueryData<StudyPlanResponse>(planKey, (previous) => {
        if (!previous?.plan) return previous;
        const items = previous.plan.items.map((item) =>
          item.id === updated.id ? updated : item,
        );
        const completedCount = items.filter((item) => item.completed).length;
        const totalCount = items.length;
        return {
          ...previous,
          plan: {
            ...previous.plan,
            items,
            completed_count: completedCount,
            total_count: totalCount,
            completion_percent:
              totalCount === 0
                ? 0
                : Math.round((completedCount / totalCount) * 100),
            updated_at: updated.completed_at ?? previous.plan.updated_at,
          },
        };
      });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: planKey }),
        queryClient.invalidateQueries({
          queryKey: ['dashboard', userId],
        }),
      ]);
    },
  });
}
