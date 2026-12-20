import { env } from '@/config/env';
import type {
  AIStatus,
  ApiErrorBody,
  Conversation,
  ConversationCreatePayload,
  ConversationDetail,
  ConversationUpdatePayload,
  DashboardResponse,
  DocumentContentResponse,
  DocumentListResponse,
  DocumentStatus,
  DocumentStatusResponse,
  FlashcardGenerateResponse,
  FlashcardListResponse,
  HealthResponse,
  InterestCategory,
  Language,
  OnboardingPayload,
  PracticeAnswerInput,
  PracticeQuestionGenerateResponse,
  PracticeQuestionListResponse,
  PracticeSubmitResponse,
  Profile,
  ProfileUpdatePayload,
  QuestionType,
  SendMessageResponse,
  StudyDocument,
  SummaryGenerateResponse,
  SummaryListResponse,
  SummaryOut,
  SummaryType,
} from '@/types/api';

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fields: { field: string; message: string }[];

  constructor(message: string, options: { status: number; code: string; fields?: { field: string; message: string }[] }) {
    super(message);
    this.name = 'ApiError';
    this.status = options.status;
    this.code = options.code;
    this.fields = options.fields ?? [];
  }
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
  token?: string;
  body?: unknown;
  signal?: AbortSignal;
}

function apiErrorFromPayload(status: number, payload: unknown): ApiError {
  const errorBody = payload as Partial<ApiErrorBody> | null;
  const error = errorBody?.error;
  return new ApiError(error?.message ?? `Request failed with status ${status}.`, {
    status,
    code: error?.code ?? 'request_failed',
    fields: error?.fields,
  });
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', token, body, signal } = options;
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (token) headers.Authorization = `Bearer ${token}`;

  let response: Response;
  try {
    response = await fetch(`${env.apiBaseUrl}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    throw new ApiError(
      'Could not reach the BrainBridge API. Check your connection and that the backend is running.',
      { status: 0, code: 'network_error' },
    );
  }

  if (response.status === 204) return undefined as T;

  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }

  if (!response.ok) {
    throw apiErrorFromPayload(response.status, payload);
  }

  return payload as T;
}

function withQuery(
  path: string,
  params: Record<string, string | number | undefined | null>,
): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') {
      search.set(key, String(value));
    }
  }
  const query = search.toString();
  return query ? `${path}?${query}` : path;
}

export interface UploadDocumentOptions {
  onProgress?: (percent: number) => void;
  signal?: AbortSignal;
}

export interface DocumentListParams {
  limit?: number;
  offset?: number;
  status?: DocumentStatus;
}

export interface PageParams {
  limit?: number;
  offset?: number;
}

export interface SummaryGeneratePayload {
  summary_type: SummaryType;
  language?: Language;
  regenerate?: boolean;
}

export interface FlashcardGeneratePayload {
  count?: number;
  language?: Language;
}

export interface PracticeGeneratePayload {
  count?: number;
  language?: Language;
  question_types?: QuestionType[];
}

export const api = {
  health: (signal?: AbortSignal) => request<HealthResponse>('/health', { signal }),

  getProfile: (token: string) => request<Profile>('/profile', { token }),

  submitOnboarding: (token: string, payload: OnboardingPayload) =>
    request<Profile>('/profile/onboarding', { method: 'POST', token, body: payload }),

  updateProfile: (token: string, payload: ProfileUpdatePayload) =>
    request<Profile>('/profile', { method: 'PATCH', token, body: payload }),

  replaceInterests: (token: string, interests: InterestCategory[]) =>
    request<Profile>('/profile/interests', {
      method: 'PUT',
      token,
      body: { interests },
    }),

  getDashboard: (token: string) => request<DashboardResponse>('/dashboard', { token }),

  getAIStatus: (token: string) => request<AIStatus>('/ai/status', { token }),

  listConversations: (token: string) =>
    request<Conversation[]>('/assistant/conversations', { token }),

  createConversation: (token: string, payload: ConversationCreatePayload = {}) =>
    request<Conversation>('/assistant/conversations', {
      method: 'POST',
      token,
      body: payload,
    }),

  getConversation: (token: string, conversationId: string) =>
    request<ConversationDetail>(
      `/assistant/conversations/${encodeURIComponent(conversationId)}`,
      { token },
    ),

  updateConversation: (
    token: string,
    conversationId: string,
    payload: ConversationUpdatePayload,
  ) =>
    request<Conversation>(
      `/assistant/conversations/${encodeURIComponent(conversationId)}`,
      { method: 'PATCH', token, body: payload },
    ),

  deleteConversation: (token: string, conversationId: string) =>
    request<void>(`/assistant/conversations/${encodeURIComponent(conversationId)}`, {
      method: 'DELETE',
      token,
    }),

  /**
   * Send a chat message. When `documentIds` is provided the server replaces the
   * conversation's grounded-document selection (`[]` clears it); when omitted the
   * existing selection is kept.
   */
  sendMessage: (
    token: string,
    conversationId: string,
    content: string,
    documentIds?: string[],
  ) =>
    request<SendMessageResponse>(
      `/assistant/conversations/${encodeURIComponent(conversationId)}/messages`,
      {
        method: 'POST',
        token,
        body:
          documentIds === undefined ? { content } : { content, document_ids: documentIds },
      },
    ),

  // -------------------------------------------------------------------------
  // Study documents
  // -------------------------------------------------------------------------

  listDocuments: (token: string, params: DocumentListParams = {}) =>
    request<DocumentListResponse>(
      withQuery('/documents', {
        limit: params.limit,
        offset: params.offset,
        status: params.status,
      }),
      { token },
    ),

  getDocument: (token: string, documentId: string) =>
    request<StudyDocument>(`/documents/${encodeURIComponent(documentId)}`, { token }),

  getDocumentStatus: (token: string, documentId: string) =>
    request<DocumentStatusResponse>(
      `/documents/${encodeURIComponent(documentId)}/status`,
      { token },
    ),

  getDocumentContent: (token: string, documentId: string, params: PageParams = {}) =>
    request<DocumentContentResponse>(
      withQuery(`/documents/${encodeURIComponent(documentId)}/content`, {
        limit: params.limit,
        offset: params.offset,
      }),
      { token },
    ),

  retryDocument: (token: string, documentId: string) =>
    request<StudyDocument>(`/documents/${encodeURIComponent(documentId)}/retry`, {
      method: 'POST',
      token,
    }),

  deleteDocument: (token: string, documentId: string) =>
    request<void>(`/documents/${encodeURIComponent(documentId)}`, {
      method: 'DELETE',
      token,
    }),

  /**
   * Upload a PDF/PPTX file as multipart form data with real upload progress.
   * Uses XMLHttpRequest because fetch does not expose upload progress events.
   */
  uploadDocument: (
    token: string,
    file: File,
    options: UploadDocumentOptions = {},
  ): Promise<StudyDocument> =>
    new Promise<StudyDocument>((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', `${env.apiBaseUrl}/documents`);
      xhr.setRequestHeader('Accept', 'application/json');
      xhr.setRequestHeader('Authorization', `Bearer ${token}`);

      const onAbort = () => xhr.abort();
      if (options.signal) {
        if (options.signal.aborted) {
          reject(new DOMException('Upload aborted', 'AbortError'));
          return;
        }
        options.signal.addEventListener('abort', onAbort, { once: true });
      }
      const cleanup = () => options.signal?.removeEventListener('abort', onAbort);

      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && event.total > 0 && options.onProgress) {
          options.onProgress(Math.min(100, Math.round((event.loaded / event.total) * 100)));
        }
      };
      xhr.onload = () => {
        cleanup();
        let payload: unknown = null;
        try {
          payload = xhr.responseText ? JSON.parse(xhr.responseText) : null;
        } catch {
          payload = null;
        }
        if (xhr.status >= 200 && xhr.status < 300) {
          options.onProgress?.(100);
          resolve(payload as StudyDocument);
        } else {
          reject(apiErrorFromPayload(xhr.status, payload));
        }
      };
      xhr.onerror = () => {
        cleanup();
        reject(
          new ApiError(
            'Could not reach the BrainBridge API. Check your connection and that the backend is running.',
            { status: 0, code: 'network_error' },
          ),
        );
      };
      xhr.onabort = () => {
        cleanup();
        reject(new DOMException('Upload aborted', 'AbortError'));
      };

      const form = new FormData();
      form.append('file', file, file.name);
      xhr.send(form);
    }),

  // -------------------------------------------------------------------------
  // Summaries, key points, definitions and revision notes
  // -------------------------------------------------------------------------

  generateSummary: (token: string, documentId: string, payload: SummaryGeneratePayload) =>
    request<SummaryGenerateResponse>(
      `/documents/${encodeURIComponent(documentId)}/summaries`,
      { method: 'POST', token, body: payload },
    ),

  listSummaries: (token: string, documentId: string) =>
    request<SummaryListResponse>(
      `/documents/${encodeURIComponent(documentId)}/summaries`,
      { token },
    ),

  regenerateSummary: (token: string, documentId: string, summaryId: string) =>
    request<SummaryOut>(
      `/documents/${encodeURIComponent(documentId)}/summaries/${encodeURIComponent(summaryId)}/regenerate`,
      { method: 'POST', token },
    ),

  deleteSummary: (token: string, documentId: string, summaryId: string) =>
    request<void>(
      `/documents/${encodeURIComponent(documentId)}/summaries/${encodeURIComponent(summaryId)}`,
      { method: 'DELETE', token },
    ),

  // -------------------------------------------------------------------------
  // Flashcards
  // -------------------------------------------------------------------------

  generateFlashcards: (token: string, documentId: string, payload: FlashcardGeneratePayload) =>
    request<FlashcardGenerateResponse>(
      `/documents/${encodeURIComponent(documentId)}/flashcards`,
      { method: 'POST', token, body: payload },
    ),

  listFlashcards: (token: string, documentId: string, params: PageParams = {}) =>
    request<FlashcardListResponse>(
      withQuery(`/documents/${encodeURIComponent(documentId)}/flashcards`, {
        limit: params.limit,
        offset: params.offset,
      }),
      { token },
    ),

  deleteFlashcard: (token: string, documentId: string, flashcardId: string) =>
    request<void>(
      `/documents/${encodeURIComponent(documentId)}/flashcards/${encodeURIComponent(flashcardId)}`,
      { method: 'DELETE', token },
    ),

  // -------------------------------------------------------------------------
  // Practice questions
  // -------------------------------------------------------------------------

  generatePracticeQuestions: (
    token: string,
    documentId: string,
    payload: PracticeGeneratePayload,
  ) =>
    request<PracticeQuestionGenerateResponse>(
      `/documents/${encodeURIComponent(documentId)}/practice-questions`,
      { method: 'POST', token, body: payload },
    ),

  listPracticeQuestions: (token: string, documentId: string, params: PageParams = {}) =>
    request<PracticeQuestionListResponse>(
      withQuery(`/documents/${encodeURIComponent(documentId)}/practice-questions`, {
        limit: params.limit,
        offset: params.offset,
      }),
      { token },
    ),

  submitPracticeAnswers: (
    token: string,
    documentId: string,
    answers: PracticeAnswerInput[],
  ) =>
    request<PracticeSubmitResponse>(
      `/documents/${encodeURIComponent(documentId)}/practice-questions/submit`,
      { method: 'POST', token, body: { answers } },
    ),
};
