import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ToastProvider } from '@/context/ToastContext';
import { HistoryPage } from '@/pages/HistoryPage';
import { ApiError } from '@/services/api';
import {
  makeHistoryItem,
  makeHistoryList,
  makeSavedList,
  makeVideo,
} from '@/test/resourceFixtures';

const apiMocks = vi.hoisted(() => ({
  listResourceHistory: vi.fn(),
  listSavedResources: vi.fn(),
  getBook: vi.fn(),
  getVideo: vi.fn(),
  unsaveBook: vi.fn(),
  unsaveVideo: vi.fn(),
  saveBook: vi.fn(),
  saveVideo: vi.fn(),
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

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, retryDelay: 0, gcTime: Infinity },
      mutations: { retry: false },
    },
  });
  return render(
    <MemoryRouter initialEntries={['/history']}>
      <ToastProvider>
        <QueryClientProvider client={queryClient}>
          <HistoryPage />
        </QueryClientProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

const searchedBook = makeHistoryItem({
  id: 'h1',
  resource_type: 'book',
  provider: 'google_books',
  provider_id: null,
  action: 'searched',
  query: 'python',
  created_at: '2026-12-20T10:00:00Z',
});
const viewedVideo = makeHistoryItem({
  id: 'h2',
  resource_type: 'video',
  provider: 'youtube',
  provider_id: 'abc123XYZ',
  action: 'viewed',
  created_at: '2026-12-20T11:00:00Z',
});
const savedBook = makeHistoryItem({
  id: 'h3',
  resource_type: 'book',
  provider: 'open_library',
  provider_id: 'works/OL123W',
  action: 'saved',
  created_at: '2026-12-20T12:00:00Z',
});
const unsavedVideo = makeHistoryItem({
  id: 'h4',
  resource_type: 'video',
  provider: 'youtube',
  provider_id: 'vid4',
  action: 'unsaved',
  created_at: '2026-12-20T13:00:00Z',
});

beforeEach(() => {
  Object.values(apiMocks).forEach((mock) => mock.mockReset());
  apiMocks.listSavedResources.mockResolvedValue(makeSavedList([], { limit: 50 }));
  apiMocks.listResourceHistory.mockResolvedValue(makeHistoryList([]));
  apiMocks.getBook.mockResolvedValue(undefined);
  apiMocks.getVideo.mockResolvedValue(makeVideo());
});

describe('HistoryPage', () => {
  it('shows real activity, filters by action and resource type, and clears filters', async () => {
    const user = userEvent.setup();
    apiMocks.listResourceHistory.mockImplementation(
      (
        _token: string,
        params: { resource_type?: string; action?: string },
      ) => {
        if (params.resource_type === 'video' && params.action === 'searched') {
          return Promise.resolve(makeHistoryList([]));
        }
        if (params.action === 'searched') {
          return Promise.resolve(makeHistoryList([searchedBook]));
        }
        return Promise.resolve(
          makeHistoryList([searchedBook, viewedVideo, savedBook, unsavedVideo]),
        );
      },
    );

    renderPage();

    expect(
      screen.getByRole('heading', { name: 'Resource History' }),
    ).toBeInTheDocument();
    expect(apiMocks.listResourceHistory).toHaveBeenCalledWith(
      'test-token',
      { resource_type: undefined, action: undefined, limit: 20, offset: 0 },
      expect.anything(),
    );

    const list = await screen.findByRole('list', { name: 'Resource history entries' });
    expect(within(list).getAllByRole('listitem')).toHaveLength(4);
    expect(within(list).getByText('Query:')).toBeInTheDocument();
    expect(within(list).getByText('“python”')).toBeInTheDocument();
    expect(within(list).getByText('Resource ID: abc123XYZ')).toBeInTheDocument();
    expect(within(list).getByText('Resource ID: works/OL123W')).toBeInTheDocument();
    expect(within(list).getByText('Google Books')).toBeInTheDocument();
    expect(within(list).getAllByText('YouTube')).toHaveLength(2);
    expect(within(list).getByText('Open Library')).toBeInTheDocument();
    expect(within(list).getByText('Searched')).toBeInTheDocument();
    expect(within(list).getByText('Viewed')).toBeInTheDocument();
    expect(within(list).getByText('Saved')).toBeInTheDocument();
    expect(within(list).getByText('Removed from saved')).toBeInTheDocument();
    expect(within(list).getByText('Saved book to your library')).toBeInTheDocument();
    expect(
      within(list).getByText('Removed video from your saved library'),
    ).toBeInTheDocument();
    expect(within(list).getByText('Viewed video details')).toBeInTheDocument();
    expect(within(list).getAllByRole('link', { name: 'Search books' })).toHaveLength(1);
    expect(within(list).getByRole('link', { name: 'Search books' })).toHaveAttribute(
      'href',
      '/books',
    );
    expect(list.querySelectorAll('time')).toHaveLength(4);

    await user.selectOptions(screen.getByLabelText('Action'), 'searched');
    await waitFor(() => {
      expect(apiMocks.listResourceHistory).toHaveBeenCalledWith(
        'test-token',
        { resource_type: undefined, action: 'searched', limit: 20, offset: 0 },
        expect.anything(),
      );
    });
    await waitFor(() => {
      expect(
        within(screen.getByRole('list', { name: 'Resource history entries' })).getAllByRole(
          'listitem',
        ),
      ).toHaveLength(1);
    });
    expect(within(list).queryByText('Viewed video details')).not.toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: 'Videos' }));
    await waitFor(() => {
      expect(apiMocks.listResourceHistory).toHaveBeenCalledWith(
        'test-token',
        { resource_type: 'video', action: 'searched', limit: 20, offset: 0 },
        expect.anything(),
      );
    });
    expect(await screen.findByText('No matching activity')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Clear filters' }));
    await waitFor(() => {
      expect(apiMocks.listResourceHistory).toHaveBeenCalledWith(
        'test-token',
        { resource_type: undefined, action: undefined, limit: 20, offset: 0 },
        expect.anything(),
      );
    });
    expect(await screen.findByText('“python”')).toBeInTheDocument();
    expect(screen.getAllByRole('listitem').length).toBeGreaterThanOrEqual(4);
  });

  it('loads more history with offset pagination and shows the end state', async () => {
    const user = userEvent.setup();
    const itemOne = makeHistoryItem({ id: 'p1', action: 'viewed', provider_id: 'b1' });
    const itemTwo = makeHistoryItem({
      id: 'p2',
      action: 'searched',
      provider_id: null,
      query: 'algebra',
    });
    apiMocks.listResourceHistory.mockImplementation(
      (_token: string, params: { offset?: number }) => {
        if (params.offset === 1) {
          return Promise.resolve(makeHistoryList([itemTwo], { total: 2, offset: 1 }));
        }
        return Promise.resolve(makeHistoryList([itemOne], { total: 2, offset: 0 }));
      },
    );

    renderPage();

    expect(await screen.findByText('Showing 1 of 2 history entries')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Load more' }));
    await waitFor(() => {
      expect(apiMocks.listResourceHistory).toHaveBeenCalledWith(
        'test-token',
        { resource_type: undefined, action: undefined, limit: 20, offset: 1 },
        expect.anything(),
      );
    });
    expect(await screen.findByText('“algebra”')).toBeInTheDocument();
    expect(screen.getByText('Showing 2 of 2 history entries')).toBeInTheDocument();
    expect(screen.getByText("You've reached the end of your resource history.")).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Load more' })).not.toBeInTheDocument();
  });

  it('shows an empty history state before any activity exists', async () => {
    renderPage();
    expect(await screen.findByText('No resource history yet')).toBeInTheDocument();
    expect(
      screen.getByText(
        'Search for books or videos, open their details, or save them and your activity will appear here.',
      ),
    ).toBeInTheDocument();
  });

  it('shows loading then provider details for a history entry and records the view via GET', async () => {
    const user = userEvent.setup();
    apiMocks.listResourceHistory.mockResolvedValue(makeHistoryList([viewedVideo]));

    let resolveVideo!: (value: ReturnType<typeof makeVideo>) => void;
    const pendingVideo = new Promise<ReturnType<typeof makeVideo>>((resolve) => {
      resolveVideo = resolve;
    });
    apiMocks.getVideo.mockImplementation(() => pendingVideo);

    renderPage();
    await screen.findByText('Resource ID: abc123XYZ');

    await user.click(
      screen.getByRole('button', { name: 'View details for YouTube resource abc123XYZ' }),
    );
    const loadingDialog = await screen.findByRole('dialog', { name: 'Video details' });
    expect(within(loadingDialog).getByText('Loading video details…')).toBeInTheDocument();
    expect(apiMocks.getVideo).toHaveBeenCalledWith(
      'test-token',
      'abc123XYZ',
      expect.anything(),
    );

    resolveVideo(makeVideo());
    const dialog = await screen.findByRole('dialog', { name: 'Python Basics' });
    expect(within(dialog).getByText('Learn Python')).toBeInTheDocument();
    expect(
      within(dialog).getByText('Learn Python fundamentals with clear examples.'),
    ).toBeInTheDocument();
    expect(
      within(dialog).getByRole('link', { name: 'Open Python Basics on YouTube' }),
    ).toHaveAttribute('href', 'https://www.youtube.com/watch?v=abc123XYZ');

    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('shows an auth-expired error with retry when history cannot load', async () => {
    const user = userEvent.setup();
    const authFailure = new ApiError('Authentication required.', {
      status: 401,
      code: 'not_authenticated',
    });
    apiMocks.listResourceHistory
      .mockRejectedValueOnce(authFailure)
      .mockResolvedValue(makeHistoryList([viewedVideo]));

    renderPage();

    expect(await screen.findByText('Your session has expired')).toBeInTheDocument();
    expect(
      screen.getByText('Your session has expired. Sign in again to continue.'),
    ).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('Resource ID: abc123XYZ')).toBeInTheDocument();
  });
});
