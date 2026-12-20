import { useQuery } from '@tanstack/react-query';

import { useAuth } from '@/context/AuthContext';
import { ApiError, api } from '@/services/api';

export function conversationsQueryKey(userId: string | null) {
  return ['conversations', userId] as const;
}

export function conversationQueryKey(userId: string | null, conversationId: string | null) {
  return ['conversation', userId, conversationId] as const;
}

export function aiStatusQueryKey(userId: string | null) {
  return ['ai-status', userId] as const;
}

export function useConversations() {
  const { session, userId } = useAuth();
  const token = session?.access_token;

  return useQuery({
    queryKey: conversationsQueryKey(userId),
    queryFn: () => api.listConversations(token as string),
    enabled: Boolean(token && userId),
    staleTime: 15_000,
    retry: 1,
  });
}

export function useConversation(conversationId: string | null) {
  const { session, userId } = useAuth();
  const token = session?.access_token;

  return useQuery({
    queryKey: conversationQueryKey(userId, conversationId),
    queryFn: () => api.getConversation(token as string, conversationId as string),
    enabled: Boolean(token && userId && conversationId),
    staleTime: 15_000,
    retry: (failureCount, error) => {
      // A missing or inaccessible conversation will not appear on retry.
      if (error instanceof ApiError && error.status === 404) return false;
      return failureCount < 1;
    },
  });
}

export function useAIStatus() {
  const { session, userId } = useAuth();
  const token = session?.access_token;

  return useQuery({
    queryKey: aiStatusQueryKey(userId),
    queryFn: () => api.getAIStatus(token as string),
    enabled: Boolean(token && userId),
    staleTime: 60_000,
    retry: 0,
  });
}
