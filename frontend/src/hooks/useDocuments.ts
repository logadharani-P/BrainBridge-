import { useQuery } from '@tanstack/react-query';

import { useAuth } from '@/context/AuthContext';
import { api, type DocumentListParams } from '@/services/api';
import { isProcessingStatus } from '@/utils/materials';

export function documentsQueryKey(userId: string | null, params: DocumentListParams = {}) {
  return ['documents', userId, params] as const;
}

export function readyDocumentsQueryKey(userId: string | null) {
  return ['documents', userId, 'ready'] as const;
}

export function documentStatusQueryKey(userId: string | null, documentId: string | null) {
  return ['document-status', userId, documentId] as const;
}

export function documentContentQueryKey(
  userId: string | null,
  documentId: string | null,
  limit: number,
  offset: number,
) {
  return ['document-content', userId, documentId, limit, offset] as const;
}

export function documentSummariesQueryKey(userId: string | null, documentId: string | null) {
  return ['document-summaries', userId, documentId] as const;
}

export function documentFlashcardsQueryKey(userId: string | null, documentId: string | null) {
  return ['document-flashcards', userId, documentId] as const;
}

export function documentPracticeQueryKey(userId: string | null, documentId: string | null) {
  return ['document-practice', userId, documentId] as const;
}

/** Paginated list of the student's documents; polls while any item is processing. */
export function useDocuments(params: DocumentListParams = {}) {
  const { session, userId } = useAuth();
  const token = session?.access_token;

  return useQuery({
    queryKey: documentsQueryKey(userId, params),
    queryFn: () => api.listDocuments(token as string, params),
    enabled: Boolean(token && userId),
    staleTime: 10_000,
    retry: 1,
    refetchInterval: (query) => {
      const data = query.state.data;
      return data?.items.some((item) => isProcessingStatus(item.status)) ? 1500 : false;
    },
  });
}

/** Ready documents the student can ground AI answers in. */
export function useReadyDocuments(enabled = true) {
  const { session, userId } = useAuth();
  const token = session?.access_token;

  return useQuery({
    queryKey: readyDocumentsQueryKey(userId),
    queryFn: () => api.listDocuments(token as string, { status: 'ready', limit: 50 }),
    enabled: Boolean(token && userId && enabled),
    staleTime: 15_000,
    retry: 1,
  });
}

/** Poll a document's processing status until it reaches a terminal state. */
export function useDocumentStatus(documentId: string | null, enabled = true) {
  const { session, userId } = useAuth();
  const token = session?.access_token;

  return useQuery({
    queryKey: documentStatusQueryKey(userId, documentId),
    queryFn: () => api.getDocumentStatus(token as string, documentId as string),
    enabled: Boolean(token && userId && documentId && enabled),
    staleTime: 0,
    retry: 1,
    refetchInterval: (query) => {
      const data = query.state.data;
      return data && isProcessingStatus(data.status) ? 1500 : false;
    },
  });
}

export function useDocumentSummaries(documentId: string | null, enabled = true) {
  const { session, userId } = useAuth();
  const token = session?.access_token;

  return useQuery({
    queryKey: documentSummariesQueryKey(userId, documentId),
    queryFn: () => api.listSummaries(token as string, documentId as string),
    enabled: Boolean(token && userId && documentId && enabled),
    staleTime: 30_000,
    retry: 1,
  });
}

export function useDocumentFlashcards(documentId: string | null, enabled = true) {
  const { session, userId } = useAuth();
  const token = session?.access_token;

  return useQuery({
    queryKey: documentFlashcardsQueryKey(userId, documentId),
    queryFn: () => api.listFlashcards(token as string, documentId as string, { limit: 100 }),
    enabled: Boolean(token && userId && documentId && enabled),
    staleTime: 15_000,
    retry: 1,
  });
}

export function useDocumentPracticeQuestions(documentId: string | null, enabled = true) {
  const { session, userId } = useAuth();
  const token = session?.access_token;

  return useQuery({
    queryKey: documentPracticeQueryKey(userId, documentId),
    queryFn: () =>
      api.listPracticeQuestions(token as string, documentId as string, { limit: 100 }),
    enabled: Boolean(token && userId && documentId && enabled),
    staleTime: 15_000,
    retry: 1,
  });
}
