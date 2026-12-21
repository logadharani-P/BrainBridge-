import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ToastProvider } from '@/context/ToastContext';
import { AssistantPage } from '@/pages/AssistantPage';
import type {
  AIStatus,
  ChatMessage,
  Citation,
  Conversation,
  ConversationDetail,
  Profile,
  SendMessageResponse,
  StudyDocument,
} from '@/types/api';

const apiMocks = vi.hoisted(() => ({
  getProfile: vi.fn(),
  getAIStatus: vi.fn(),
  listConversations: vi.fn(),
  createConversation: vi.fn(),
  getConversation: vi.fn(),
  updateConversation: vi.fn(),
  deleteConversation: vi.fn(),
  sendMessage: vi.fn(),
  listDocuments: vi.fn(),
}));

vi.mock('@/services/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/services/api')>();
  return {
    ...actual,
    api: {
      ...actual.api,
      ...apiMocks,
    },
  };
});

vi.mock('@/context/AuthContext', () => ({
  useAuth: () => ({
    configured: true,
    initializing: false,
    session: { access_token: 'test-token' },
    userId: 'user-1',
    userEmail: 'meera@example.edu',
  }),
}));

const profile: Profile = {
  id: 'profile-1',
  email: 'meera@example.edu',
  full_name: 'Meera Raman',
  academic_level: 'undergraduate',
  programme: 'Computer Science and Engineering',
  current_year: 2,
  current_semester: 4,
  preferred_language: 'en',
  learning_style: 'visual',
  onboarding_completed: true,
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
  interests: [],
};

const aiStatus: AIStatus = {
  provider: 'gemini',
  model: 'gemini-2.5-flash',
  configured: true,
  timeout_seconds: 30,
};

function makeConversation(overrides: Partial<Conversation> = {}): Conversation {
  return {
    id: 'conv-1',
    title: 'Mitosis questions',
    language: 'en',
    created_at: '2026-12-20T10:00:00Z',
    updated_at: '2026-12-20T10:05:00Z',
    message_count: 2,
    active_document_ids: [],
    ...overrides,
  };
}

function makeMessage(
  overrides: Partial<ChatMessage> & Pick<ChatMessage, 'id' | 'role' | 'content' | 'position'>,
): ChatMessage {
  return {
    conversation_id: 'conv-1',
    provider: null,
    model: null,
    prompt_tokens: null,
    completion_tokens: null,
    total_tokens: null,
    created_at: '2026-12-20T10:00:00Z',
    ...overrides,
  };
}

function makeDocument(overrides: Partial<StudyDocument> = {}): StudyDocument {
  return {
    id: 'doc-1',
    filename: 'biology.pdf',
    file_type: 'pdf',
    mime_type: 'application/pdf',
    file_size_bytes: 2048,
    status: 'ready',
    error_code: null,
    error_message: null,
    page_count: 12,
    slide_count: null,
    chunk_count: 30,
    embedding_model: 'gemini-embedding-001',
    embedding_dimension: 768,
    processed_at: '2026-12-20T10:01:00Z',
    created_at: '2026-12-20T10:00:00Z',
    updated_at: '2026-12-20T10:01:00Z',
    ...overrides,
  };
}

const citation: Citation = {
  document_id: 'doc-1',
  document_name: 'biology.pdf',
  file_type: 'pdf',
  page_number: 12,
  slide_number: null,
  label: '[biology.pdf, Page 12]',
  section_title: 'Mitosis',
  chunk_index: 3,
};

const documentList = {
  items: [makeDocument()],
  total: 1,
  limit: 50,
  offset: 0,
};

const conversation = makeConversation({ active_document_ids: ['doc-1'] });
const conversationDetail: ConversationDetail = {
  ...conversation,
  messages: [
    makeMessage({
      id: 'msg-1',
      role: 'user',
      content: 'What is mitosis?',
      position: 1,
    }),
    makeMessage({
      id: 'msg-2',
      role: 'assistant',
      content: 'Mitosis is cell division that produces two identical cells [biology.pdf, Page 12].',
      position: 2,
      provider: 'gemini',
      model: 'gemini-2.5-flash',
      citations: [citation],
      sources: [citation],
    }),
  ],
};

function LocationProbe() {
  const location = useLocation();
  return <div data-testid="location">{location.pathname}</div>;
}

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, retryDelay: 0, gcTime: Infinity },
      mutations: { retry: false },
    },
  });
  return render(
    <MemoryRouter initialEntries={['/assistant']}>
      <LocationProbe />
      <ToastProvider>
        <QueryClientProvider client={queryClient}>
          <AssistantPage />
        </QueryClientProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  Object.values(apiMocks).forEach((mock) => mock.mockReset());
  apiMocks.getProfile.mockResolvedValue(profile);
  apiMocks.getAIStatus.mockResolvedValue(aiStatus);
  apiMocks.listConversations.mockResolvedValue([]);
  apiMocks.listDocuments.mockResolvedValue(documentList);
});

describe('AssistantPage document grounding', () => {
  it('selects a ready document, sends it with the message and opens a cited source', async () => {
    const user = userEvent.setup();
    const created = makeConversation({
      id: 'conv-new',
      title: 'New conversation',
      message_count: 0,
      active_document_ids: [],
    });
    apiMocks.createConversation.mockResolvedValue(created);
    apiMocks.sendMessage.mockResolvedValue({
      conversation: makeConversation({
        id: 'conv-new',
        title: 'Explain mitosis',
        message_count: 2,
        active_document_ids: ['doc-1'],
      }),
      user_message: makeMessage({
        id: 'new-msg-1',
        conversation_id: 'conv-new',
        role: 'user',
        content: 'Explain mitosis',
        position: 1,
      }),
      assistant_message: makeMessage({
        id: 'new-msg-2',
        conversation_id: 'conv-new',
        role: 'assistant',
        content: 'Mitosis produces two identical cells [biology.pdf, Page 12].',
        position: 2,
        provider: 'gemini',
        model: 'gemini-2.5-flash',
        citations: [citation],
        sources: [citation],
      }),
    } satisfies SendMessageResponse);

    renderPage();

    await user.click(
      await screen.findByRole('button', { name: /general answer \(no documents\)/i }),
    );

    const checkbox = await screen.findByRole('checkbox', { name: /biology\.pdf/i });
    expect(apiMocks.listDocuments).toHaveBeenCalledWith('test-token', {
      status: 'ready',
      limit: 50,
    });
    await user.click(checkbox);
    expect(
      screen.getByRole('button', { name: /grounded in 1 document/i }),
    ).toBeInTheDocument();

    await user.type(screen.getByLabelText(/message brainbridge/i), 'Explain mitosis');
    await user.click(screen.getByRole('button', { name: /send message/i }));

    await waitFor(() => {
      expect(apiMocks.sendMessage).toHaveBeenCalledWith(
        'test-token',
        'conv-new',
        'Explain mitosis',
        ['doc-1'],
      );
    });

    expect(
      await screen.findByText('Mitosis produces two identical cells [biology.pdf, Page 12].'),
    ).toBeInTheDocument();
    const sourceButton = await screen.findByRole('button', {
      name: /open cited source \[biology\.pdf, page 12\]/i,
    });
    expect(sourceButton).toBeInTheDocument();

    await user.click(sourceButton);
    expect(screen.getByTestId('location')).toHaveTextContent('/materials');
  });

  it('keeps an existing conversation selection on a follow-up and renders saved citations', async () => {
    const user = userEvent.setup();
    apiMocks.listConversations.mockResolvedValue([conversation]);
    apiMocks.getConversation.mockResolvedValue(conversationDetail);
    apiMocks.sendMessage.mockResolvedValue({
      conversation: makeConversation({ message_count: 4, active_document_ids: ['doc-1'] }),
      user_message: makeMessage({
        id: 'msg-3',
        role: 'user',
        content: 'Why does it matter?',
        position: 3,
      }),
      assistant_message: makeMessage({
        id: 'msg-4',
        role: 'assistant',
        content: 'It keeps the chromosome number stable [biology.pdf, Page 12].',
        position: 4,
        provider: 'gemini',
        model: 'gemini-2.5-flash',
        citations: [citation],
        sources: [citation],
      }),
    } satisfies SendMessageResponse);

    renderPage();
    await user.click(await screen.findByRole('button', { name: /^Mitosis questions/ }));

    expect(
      await screen.findByRole('button', { name: /grounded in 1 document/i }),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole('button', {
        name: /open cited source \[biology\.pdf, page 12\]/i,
      }),
    ).toBeInTheDocument();

    await user.type(screen.getByLabelText(/message brainbridge/i), 'Why does it matter?');
    await user.click(screen.getByRole('button', { name: /send message/i }));

    await waitFor(() => {
      expect(apiMocks.sendMessage).toHaveBeenCalledWith(
        'test-token',
        'conv-1',
        'Why does it matter?',
      );
    });
    expect(
      await screen.findByText('It keeps the chromosome number stable [biology.pdf, Page 12].'),
    ).toBeInTheDocument();
  });

  it('clears the grounded selection by sending an explicit empty list', async () => {
    const user = userEvent.setup();
    apiMocks.listConversations.mockResolvedValue([conversation]);
    apiMocks.getConversation.mockResolvedValue(conversationDetail);
    apiMocks.sendMessage.mockResolvedValue({
      conversation: makeConversation({ message_count: 4, active_document_ids: [] }),
      user_message: makeMessage({
        id: 'msg-3',
        role: 'user',
        content: 'Explain it generally',
        position: 3,
      }),
      assistant_message: makeMessage({
        id: 'msg-4',
        role: 'assistant',
        content: 'A general explanation without document citations.',
        position: 4,
        provider: 'gemini',
        model: 'gemini-2.5-flash',
      }),
    } satisfies SendMessageResponse);

    renderPage();
    await user.click(await screen.findByRole('button', { name: /^Mitosis questions/ }));
    await screen.findByRole('button', { name: /grounded in 1 document/i });

    await user.click(screen.getByRole('button', { name: /clear selection/i }));
    expect(
      screen.getByRole('button', { name: /general answer \(no documents\)/i }),
    ).toBeInTheDocument();

    await user.type(screen.getByLabelText(/message brainbridge/i), 'Explain it generally');
    await user.click(screen.getByRole('button', { name: /send message/i }));

    await waitFor(() => {
      expect(apiMocks.sendMessage).toHaveBeenCalledWith(
        'test-token',
        'conv-1',
        'Explain it generally',
        [],
      );
    });
  });
});
