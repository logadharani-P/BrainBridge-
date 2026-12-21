import { keepPreviousData, useQuery } from '@tanstack/react-query';

import { useAuth } from '@/context/AuthContext';
import { ApiError, api } from '@/services/api';

export function gamificationRetry(failureCount: number, error: unknown): boolean {
  if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
    return false;
  }
  return failureCount < 1;
}

export function gamificationKeys(userId: string | null) {
  return {
    root: ['gamification', userId] as const,
    dashboard: ['gamification', userId, 'dashboard'] as const,
    xp: (limit: number, offset: number) =>
      ['gamification', userId, 'xp', limit, offset] as const,
    activity: (limit: number, offset: number) =>
      ['gamification', userId, 'activity', limit, offset] as const,
  };
}

export function useGamificationDashboard() {
  const { session, userId } = useAuth();
  const token = session?.access_token;

  return useQuery({
    queryKey: gamificationKeys(userId).dashboard,
    queryFn: ({ signal }) => api.getGamificationDashboard(token as string, signal),
    enabled: Boolean(token && userId),
    staleTime: 15_000,
    retry: gamificationRetry,
  });
}

export function useXpHistory(limit = 20, offset = 0) {
  const { session, userId } = useAuth();
  const token = session?.access_token;

  return useQuery({
    queryKey: gamificationKeys(userId).xp(limit, offset),
    queryFn: ({ signal }) =>
      api.listXpHistory(token as string, { limit, offset }, signal),
    enabled: Boolean(token && userId),
    staleTime: 15_000,
    placeholderData: keepPreviousData,
    retry: gamificationRetry,
  });
}

export function useLearningActivityHistory(limit = 20, offset = 0) {
  const { session, userId } = useAuth();
  const token = session?.access_token;

  return useQuery({
    queryKey: gamificationKeys(userId).activity(limit, offset),
    queryFn: ({ signal }) =>
      api.listLearningActivity(token as string, { limit, offset }, signal),
    enabled: Boolean(token && userId),
    staleTime: 15_000,
    placeholderData: keepPreviousData,
    retry: gamificationRetry,
  });
}
