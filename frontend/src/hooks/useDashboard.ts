import { useQuery } from '@tanstack/react-query';

import { useAuth } from '@/context/AuthContext';
import { api } from '@/services/api';

export function useDashboard() {
  const { session, userId } = useAuth();
  const token = session?.access_token;

  return useQuery({
    queryKey: ['dashboard', userId],
    queryFn: () => api.getDashboard(token as string),
    enabled: Boolean(token && userId),
    staleTime: 30_000,
    retry: 1,
  });
}
