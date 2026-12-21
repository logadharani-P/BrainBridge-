import { useEffect, useState } from 'react';
import { useInfiniteQuery, useQuery } from '@tanstack/react-query';

import { useAuth } from '@/context/AuthContext';
import { ApiError, api } from '@/services/api';
import type {
  BookProvider,
  HistoryAction,
  MediaType,
  ResourceType,
} from '@/types/api';

export const BOOK_PAGE_SIZE = 12;
export const VIDEO_PAGE_SIZE = 12;
export const SAVED_PAGE_SIZE = 20;
export const HISTORY_PAGE_SIZE = 20;

/** Retry transient server/network failures once; never retry auth or validation errors. */
export function resourceRetry(failureCount: number, error: unknown): boolean {
  if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
    return false;
  }
  return failureCount < 1;
}

export function resourceKeys(userId: string | null) {
  return {
    root: ['resources', userId] as const,
    books: ['resources', userId, 'books'] as const,
    bookSearch: (query: string, provider: BookProvider) =>
      ['resources', userId, 'books', 'search', query, provider] as const,
    bookDetail: (provider: BookProvider | null, bookId: string | null) =>
      ['resources', userId, 'books', 'detail', provider, bookId] as const,
    videos: ['resources', userId, 'videos'] as const,
    videoSearch: (query: string) =>
      ['resources', userId, 'videos', 'search', query] as const,
    videoDetail: (videoId: string | null) =>
      ['resources', userId, 'videos', 'detail', videoId] as const,
    saved: (resourceType: ResourceType | null, limit: number) =>
      ['resources', userId, 'saved', resourceType ?? 'all', limit] as const,
    recommendations: (mediaType: MediaType, bookProvider: BookProvider | null) =>
      ['resources', userId, 'recommendations', mediaType, bookProvider] as const,
    history: (
      resourceType: ResourceType | null,
      action: HistoryAction | null,
      limit: number,
    ) =>
      [
        'resources',
        userId,
        'history',
        resourceType ?? 'all',
        action ?? 'all',
        limit,
      ] as const,
  };
}

export function useDebouncedValue<T>(value: T, delayMs = 350): T {
  const [debounced, setDebounced] = useState(value);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delayMs);
    return () => window.clearTimeout(timer);
  }, [value, delayMs]);

  return debounced;
}

export function useBookSearch(query: string, provider: BookProvider) {
  const { session, userId } = useAuth();
  const token = session?.access_token;
  const cleaned = query.trim();

  return useInfiniteQuery({
    queryKey: resourceKeys(userId).bookSearch(cleaned, provider),
    queryFn: ({ pageParam, signal }) =>
      api.searchBooks(
        token as string,
        {
          q: cleaned,
          provider,
          limit: BOOK_PAGE_SIZE,
          offset: pageParam,
        },
        signal,
      ),
    initialPageParam: 0,
    getNextPageParam: (lastPage) => {
      const next = lastPage.next_offset;
      if (next == null || next <= lastPage.offset || lastPage.items.length === 0) {
        return undefined;
      }
      return next;
    },
    enabled: Boolean(token && userId && cleaned.length > 0),
    staleTime: 30_000,
    retry: resourceRetry,
  });
}

export function useVideoSearch(query: string) {
  const { session, userId } = useAuth();
  const token = session?.access_token;
  const cleaned = query.trim();

  return useInfiniteQuery({
    queryKey: resourceKeys(userId).videoSearch(cleaned),
    queryFn: ({ pageParam, signal }) =>
      api.searchVideos(
        token as string,
        {
          q: cleaned,
          limit: VIDEO_PAGE_SIZE,
          page_token: pageParam ?? undefined,
        },
        signal,
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage, allPages) => {
      const next = lastPage.next_page_token?.trim();
      if (!next || lastPage.items.length === 0) return undefined;
      if (allPages.some((page) => page.page_token === next)) return undefined;
      return next;
    },
    enabled: Boolean(token && userId && cleaned.length > 0),
    staleTime: 30_000,
    retry: resourceRetry,
  });
}

export function useBookDetail(
  provider: BookProvider | null,
  bookId: string | null,
  enabled: boolean,
) {
  const { session, userId } = useAuth();
  const token = session?.access_token;

  return useQuery({
    queryKey: resourceKeys(userId).bookDetail(provider, bookId),
    queryFn: ({ signal }) =>
      api.getBook(token as string, provider as BookProvider, bookId as string, signal),
    enabled: Boolean(token && userId && provider && bookId && enabled),
    // Opening details records a view server-side, so always fetch when the dialog opens.
    staleTime: 0,
    retry: resourceRetry,
  });
}

export function useVideoDetail(videoId: string | null, enabled: boolean) {
  const { session, userId } = useAuth();
  const token = session?.access_token;

  return useQuery({
    queryKey: resourceKeys(userId).videoDetail(videoId),
    queryFn: ({ signal }) =>
      api.getVideo(token as string, videoId as string, signal),
    enabled: Boolean(token && userId && videoId && enabled),
    // Opening details records a view server-side, so always fetch when the dialog opens.
    staleTime: 0,
    retry: resourceRetry,
  });
}

export function useSavedResources(
  resourceType?: ResourceType,
  limit: number = SAVED_PAGE_SIZE,
  enabled = true,
) {
  const { session, userId } = useAuth();
  const token = session?.access_token;
  const type = resourceType ?? null;

  return useInfiniteQuery({
    queryKey: resourceKeys(userId).saved(type, limit),
    queryFn: ({ pageParam, signal }) =>
      api.listSavedResources(
        token as string,
        {
          resource_type: type ?? undefined,
          limit,
          offset: pageParam,
        },
        signal,
      ),
    initialPageParam: 0,
    getNextPageParam: (lastPage) => {
      if (lastPage.items.length === 0) return undefined;
      const next = lastPage.offset + lastPage.items.length;
      return next < lastPage.total ? next : undefined;
    },
    enabled: Boolean(token && userId && enabled),
    staleTime: 15_000,
    retry: resourceRetry,
  });
}

export function useRecommendations(
  mediaType: 'books' | 'videos',
  bookProvider?: BookProvider,
) {
  const { session, userId } = useAuth();
  const token = session?.access_token;
  const provider = mediaType === 'books' ? (bookProvider ?? 'google_books') : null;

  return useQuery({
    queryKey: resourceKeys(userId).recommendations(mediaType, provider),
    queryFn: ({ signal }) =>
      api.getRecommendations(
        token as string,
        {
          media_type: mediaType,
          book_provider: provider ?? undefined,
          limit: 6,
        },
        signal,
      ),
    enabled: Boolean(token && userId),
    staleTime: 30_000,
    retry: resourceRetry,
  });
}

export function useResourceHistory(
  resourceType?: ResourceType,
  action?: HistoryAction,
) {
  const { session, userId } = useAuth();
  const token = session?.access_token;
  const type = resourceType ?? null;
  const actionFilter = action ?? null;

  return useInfiniteQuery({
    queryKey: resourceKeys(userId).history(type, actionFilter, HISTORY_PAGE_SIZE),
    queryFn: ({ pageParam, signal }) =>
      api.listResourceHistory(
        token as string,
        {
          resource_type: type ?? undefined,
          action: actionFilter ?? undefined,
          limit: HISTORY_PAGE_SIZE,
          offset: pageParam,
        },
        signal,
      ),
    initialPageParam: 0,
    getNextPageParam: (lastPage) => {
      if (lastPage.items.length === 0) return undefined;
      const next = lastPage.offset + lastPage.items.length;
      return next < lastPage.total ? next : undefined;
    },
    enabled: Boolean(token && userId),
    staleTime: 0,
    refetchOnMount: 'always',
    retry: resourceRetry,
  });
}
