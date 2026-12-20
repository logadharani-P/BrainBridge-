import { useQuery } from '@tanstack/react-query';

import { useAuth } from '@/context/AuthContext';
import { api } from '@/services/api';

export function profileQueryKey(userId: string | null) {
  return ['profile', userId] as const;
}

export function useProfile() {
  const { session, userId } = useAuth();
  const token = session?.access_token;

  return useQuery({
    queryKey: profileQueryKey(userId),
    queryFn: () => api.getProfile(token as string),
    enabled: Boolean(token && userId),
    staleTime: 30_000,
    retry: 1,
  });
}
