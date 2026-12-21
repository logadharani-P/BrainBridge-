import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ToastProvider } from '@/context/ToastContext';
import { AssistantPage } from '@/pages/AssistantPage';
import { ApiError } from '@/services/api';
import type {
  AIStatus,
  ChatMessage,
  Conversation,
  ConversationDetail,
  Profile,
  SendMessageResponse,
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
    title: 'Recursion doubts',
    language: 'en',
    created_at: '2026-12-20T10:00:00Z',
    updated_at: '2026-12-20T10:05:00Z',
    message_count: 2,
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

const conversation = makeConversation();
const conversationDetail: ConversationDetail = {
  ...conversation,
  messages: [
    makeMessage({
      id: 'msg-1',
      role: 'user',
      content: 'What is recursion?',
      position: 1,
    }),
    makeMessage({
      id: 'msg-2',
      role: 'assistant',
      content: 'Recursion is a function that calls itself.',
      position: 2,
      provider: 'gemini',
      model: 'gemini-2.5-flash',
    }),
  ],
};

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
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
});

describe('AssistantPage', () => {
  it('starts a new conversation in the chosen language and shows the real reply with loading states', async () => {
    const user = userEvent.setup();
    const created = makeConversation({
      id: 'conv-new',
      title: 'New conversation',
      message_count: 0,
    });
    apiMocks.createConversation.mockResolvedValue(created);

    const pendingSend = deferred<SendMessageResponse>();
    apiMocks.sendMessage.mockReturnValue(pendingSend.promise);

    renderPage();

    expect(
      await screen.findByRole('heading', { name: /how can i help you study today/i }),
    ).toBeInTheDocument();
    expect(await screen.findByText('No conversations yet')).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText(/response language/i), 'ta');
    await user.type(
      screen.getByLabelText(/message brainbridge/i),
      'Explain pointers',
    );
    await user.click(screen.getByRole('button', { name: /send message/i }));

    await waitFor(() => {
      expect(apiMocks.createConversation).toHaveBeenCalledWith('test-token', {
        language: 'ta',
      });
      expect(apiMocks.sendMessage).toHaveBeenCalledWith(
        'test-token',
        'conv-new',
        'Explain pointers',
      );
    });

    // Loading state while the AI reply is pending.
    expect(await screen.findByText(/sending…/i)).toBeInTheDocument();
    expect(screen.getByText(/brainbridge is thinking…/i)).toBeInTheDocument();

    const result: SendMessageResponse = {
      conversation: makeConversation({
        id: 'conv-new',
        title: 'Explain pointers',
        language: 'ta',
        message_count: 2,
      }),
      user_message: makeMessage({
        id: 'new-msg-1',
        conversation_id: 'conv-new',
        role: 'user',
        content: 'Explain pointers',
        position: 1,
      }),
      assistant_message: makeMessage({
        id: 'new-msg-2',
        conversation_id: 'conv-new',
        role: 'assistant',
        content: 'Pointers store memory addresses.',
        position: 2,
        provider: 'gemini',
        model: 'gemini-2.5-flash',
        prompt_tokens: 12,
        completion_tokens: 8,
        total_tokens: 20,
      }),
    };

    await act(async () => {
      pendingSend.resolve(result);
    });

    expect(await screen.findByText('Pointers store memory addresses.')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Explain pointers' })).toBeInTheDocument();
    expect(screen.queryByText(/sending…/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/brainbridge is thinking…/i)).not.toBeInTheDocument();
    expect(screen.getByRole('article', { name: 'Your message' })).toHaveTextContent(
      'Explain pointers',
    );
    expect(screen.getByRole('article', { name: 'Assistant message' })).toHaveTextContent(
      'Pointers store memory addresses.',
    );
  });

  it('lists saved conversations and continues a previous conversation with follow-up context', async () => {
    const user = userEvent.setup();
    apiMocks.listConversations.mockResolvedValue([conversation]);
    apiMocks.getConversation.mockResolvedValue(conversationDetail);

    const followUp: SendMessageResponse = {
      conversation: makeConversation({ message_count: 4 }),
      user_message: makeMessage({
        id: 'msg-3',
        role: 'user',
        content: 'Show an example',
        position: 3,
      }),
      assistant_message: makeMessage({
        id: 'msg-4',
        role: 'assistant',
        content: 'For example, a factorial function.',
        position: 4,
        provider: 'gemini',
        model: 'gemini-2.5-flash',
      }),
    };
    apiMocks.sendMessage.mockResolvedValue(followUp);

    renderPage();

    const savedConversation = await screen.findByRole('button', {
      name: /^Recursion doubts/,
    });
    await user.click(savedConversation);

    expect(await screen.findByText('What is recursion?')).toBeInTheDocument();
    expect(
      screen.getByText('Recursion is a function that calls itself.'),
    ).toBeInTheDocument();
    expect(apiMocks.getConversation).toHaveBeenCalledWith('test-token', 'conv-1');

    await user.type(screen.getByLabelText(/message brainbridge/i), 'Show an example');
    await user.click(screen.getByRole('button', { name: /send message/i }));

    await waitFor(() => {
      expect(apiMocks.sendMessage).toHaveBeenCalledWith(
        'test-token',
        'conv-1',
        'Show an example',
      );
      expect(apiMocks.createConversation).not.toHaveBeenCalled();
    });
    expect(await screen.findByText('For example, a factorial function.')).toBeInTheDocument();
    expect(screen.getByText('What is recursion?')).toBeInTheDocument();
    expect(screen.getAllByRole('article', { name: 'Your message' })).toHaveLength(2);
  });

  it('shows an error with retry and never fabricates a reply when the AI request fails', async () => {
    const user = userEvent.setup();
    apiMocks.listConversations.mockResolvedValue([conversation]);
    apiMocks.getConversation.mockResolvedValue(conversationDetail);
    apiMocks.sendMessage
      .mockRejectedValueOnce(
        new ApiError('The AI service took too long to respond. Please try again.', {
          status: 504,
          code: 'ai_timeout',
        }),
      )
      .mockResolvedValueOnce({
        conversation: makeConversation({ message_count: 4 }),
        user_message: makeMessage({
          id: 'msg-3',
          role: 'user',
          content: 'Another question',
          position: 3,
        }),
        assistant_message: makeMessage({
          id: 'msg-4',
          role: 'assistant',
          content: 'Recovered answer from the provider.',
          position: 4,
          provider: 'gemini',
          model: 'gemini-2.5-flash',
        }),
      } satisfies SendMessageResponse);

    renderPage();
    await user.click(await screen.findByRole('button', { name: /^Recursion doubts/ }));
    await screen.findByText('What is recursion?');

    await user.type(screen.getByLabelText(/message brainbridge/i), 'Another question');
    await user.click(screen.getByRole('button', { name: /send message/i }));

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(/couldn't get a reply/i);
    expect(alert).toHaveTextContent(/took too long/i);
    expect(alert).toHaveTextContent(/your message was not saved/i);
    expect(apiMocks.sendMessage).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('article', { name: 'Your message (not sent)' })).toHaveTextContent(
      'Another question',
    );
    expect(screen.queryByText('Recovered answer from the provider.')).not.toBeInTheDocument();
    expect(screen.getAllByRole('article', { name: 'Assistant message' })).toHaveLength(1);

    await user.click(screen.getByRole('button', { name: /^retry$/i }));

    expect(
      await screen.findByText('Recovered answer from the provider.'),
    ).toBeInTheDocument();
    expect(apiMocks.sendMessage).toHaveBeenCalledTimes(2);
    expect(apiMocks.sendMessage).toHaveBeenLastCalledWith(
      'test-token',
      'conv-1',
      'Another question',
    );
    await waitFor(() => {
      expect(screen.queryByText(/couldn't get a reply/i)).not.toBeInTheDocument();
    });
    // The failed bubble was replaced by the single persisted user message.
    expect(screen.getAllByRole('article', { name: 'Your message' })).toHaveLength(2);
    expect(screen.queryByRole('article', { name: 'Your message (not sent)' })).not.toBeInTheDocument();
  });

  it('disables composing and explains when AI is not configured on the server', async () => {
    apiMocks.getAIStatus.mockResolvedValue({ ...aiStatus, configured: false });

    renderPage();

    expect(
      await screen.findByText(/ai assistant is not configured on the server/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/GEMINI_API_KEY/)).toBeInTheDocument();
    expect(screen.getByLabelText(/message brainbridge/i)).toBeDisabled();
    expect(screen.getByRole('button', { name: /send message/i })).toBeDisabled();
  });

  it('renames and deletes a conversation from the sidebar', async () => {
    const user = userEvent.setup();
    apiMocks.listConversations.mockResolvedValue([conversation]);
    apiMocks.updateConversation.mockResolvedValue(
      makeConversation({ title: 'Updated title' }),
    );
    apiMocks.deleteConversation.mockResolvedValue(undefined);

    renderPage();

    await screen.findByRole('button', { name: /^Recursion doubts/ });
    await user.click(
      screen.getByRole('button', { name: 'Rename conversation: Recursion doubts' }),
    );

    const titleInput = screen.getByLabelText('Conversation title');
    await user.clear(titleInput);
    await user.type(titleInput, 'Updated title');
    await user.click(screen.getByRole('button', { name: 'Save title' }));

    await waitFor(() => {
      expect(apiMocks.updateConversation).toHaveBeenCalledWith('test-token', 'conv-1', {
        title: 'Updated title',
      });
    });
    const renamed = await screen.findByRole('button', { name: /^Updated title/ });
    expect(renamed).toBeInTheDocument();

    await user.click(
      screen.getByRole('button', { name: 'Delete conversation: Updated title' }),
    );
    expect(
      screen.getByText(/delete this conversation and all its messages/i),
    ).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Delete' }));

    await waitFor(() => {
      expect(apiMocks.deleteConversation).toHaveBeenCalledWith('test-token', 'conv-1');
    });
    expect(await screen.findByText('No conversations yet')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Updated title/ })).not.toBeInTheDocument();
  });

  it('shows a sidebar error state and recovers when retry succeeds', async () => {
    const user = userEvent.setup();
    apiMocks.listConversations.mockRejectedValue(new Error('Network unavailable'));

    renderPage();

    expect(await screen.findByText(/couldn't load conversations/i)).toBeInTheDocument();
    expect(screen.getByText('Network unavailable')).toBeInTheDocument();

    apiMocks.listConversations.mockResolvedValue([conversation]);
    await user.click(screen.getByRole('button', { name: /^retry$/i }));

    expect(
      await screen.findByRole('button', { name: /^Recursion doubts/ }),
    ).toBeInTheDocument();
  });
});
