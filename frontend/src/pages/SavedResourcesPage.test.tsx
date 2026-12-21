import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ToastProvider } from '@/context/ToastContext';
import { SavedResourcesPage } from '@/pages/SavedResourcesPage';
import { ApiError } from '@/services/api';
import {
  makeBook,
  makeSavedBook,
  makeSavedList,
  makeSavedVideo,
  makeVideo,
} from '@/test/resourceFixtures';

const apiMocks = vi.hoisted(() => ({
  listSavedResources: vi.fn(),
  unsaveBook: vi.fn(),
  unsaveVideo: vi.fn(),
  saveBook: vi.fn(),
  saveVideo: vi.fn(),
  getBook: vi.fn(),
  getVideo: vi.fn(),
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
    <MemoryRouter initialEntries={['/saved']}>
      <ToastProvider>
        <QueryClientProvider client={queryClient}>
          <SavedResourcesPage />
        </QueryClientProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  Object.values(apiMocks).forEach((mock) => mock.mockReset());
  apiMocks.listSavedResources.mockResolvedValue(makeSavedList([]));
  apiMocks.unsaveBook.mockResolvedValue(undefined);
  apiMocks.unsaveVideo.mockResolvedValue(undefined);
  apiMocks.getBook.mockResolvedValue(makeBook());
  apiMocks.getVideo.mockResolvedValue(makeVideo());
});

describe('SavedResourcesPage', () => {
  it('shows a loading state, then saved books and videos with working type tabs', async () => {
    const user = userEvent.setup();
    const savedBook = makeSavedBook();
    const savedVideo = makeSavedVideo();

    type SavedListItem =
      | ReturnType<typeof makeSavedBook>
      | ReturnType<typeof makeSavedVideo>;
    type SavedListPage = {
      items: SavedListItem[];
      total: number;
      limit: number;
      offset: number;
    };
    let resolveAll!: (value: SavedListPage) => void;
    const allPromise = new Promise<SavedListPage>((resolve) => {
      resolveAll = resolve;
    });
    apiMocks.listSavedResources.mockImplementation(
      (_token: string, params: { resource_type?: string }) => {
        if (params.resource_type === 'video') {
          return Promise.resolve(makeSavedList([savedVideo], { limit: 20 }));
        }
        if (params.resource_type === 'book') {
          return Promise.resolve(makeSavedList([savedBook], { limit: 20 }));
        }
        return allPromise;
      },
    );

    renderPage();

    expect(screen.getByRole('heading', { name: 'Saved Library' })).toBeInTheDocument();
    expect(screen.getByText('Loading books…')).toBeInTheDocument();

    resolveAll(makeSavedList([savedBook, savedVideo], { limit: 20 }));

    expect(await screen.findByText('Clean Code')).toBeInTheDocument();
    expect(screen.getByText('Python Basics')).toBeInTheDocument();
    expect(screen.getByText('2 saved resources in this view')).toBeInTheDocument();
    expect(screen.getByText('Showing 2 of 2 saved resources')).toBeInTheDocument();
    expect(
      screen.getByText("You've reached the end of your saved resources."),
    ).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: 'Videos' }));
    await waitFor(() => {
      expect(apiMocks.listSavedResources).toHaveBeenCalledWith(
        'test-token',
        { resource_type: 'video', limit: 20, offset: 0 },
        expect.anything(),
      );
    });
    expect(await screen.findByText('Python Basics')).toBeInTheDocument();
    expect(screen.queryByText('Clean Code')).not.toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: 'Books' }));
    await waitFor(() => {
      expect(apiMocks.listSavedResources).toHaveBeenCalledWith(
        'test-token',
        { resource_type: 'book', limit: 20, offset: 0 },
        expect.anything(),
      );
    });
    expect(await screen.findByText('Clean Code')).toBeInTheDocument();
    expect(screen.queryByText('Python Basics')).not.toBeInTheDocument();
  });

  it('shows tab-specific empty states when nothing is saved', async () => {
    const user = userEvent.setup();
    renderPage();

    expect(await screen.findByText('Nothing saved yet')).toBeInTheDocument();
    const panel = screen.getByRole('tabpanel');
    expect(within(panel).getByRole('link', { name: 'Discover books' })).toHaveAttribute(
      'href',
      '/books',
    );
    expect(within(panel).getByRole('link', { name: 'Learn through videos' })).toHaveAttribute(
      'href',
      '/videos',
    );

    await user.click(screen.getByRole('tab', { name: 'Books' }));
    expect(await screen.findByText('No saved books yet')).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: 'Videos' }));
    expect(await screen.findByText('No saved videos yet')).toBeInTheDocument();
  });

  it('removes an unsaved book from the library after a successful DELETE', async () => {
    const user = userEvent.setup();
    const savedBook = makeSavedBook();
    apiMocks.listSavedResources
      .mockResolvedValueOnce(makeSavedList([savedBook], { limit: 20 }))
      .mockResolvedValue(makeSavedList([], { limit: 20 }));

    renderPage();
    await screen.findByText('Clean Code');

    await user.click(screen.getByRole('button', { name: 'Remove Clean Code from saved' }));
    await waitFor(() => {
      expect(apiMocks.unsaveBook).toHaveBeenCalledWith('test-token', 'saved-book-1');
    });
    expect(await screen.findByText('Nothing saved yet')).toBeInTheDocument();
  });

  it('retries a failed saved-library request', async () => {
    const user = userEvent.setup();
    const savedBook = makeSavedBook();
    const failure = new ApiError('Saved library is temporarily unavailable.', {
      status: 500,
      code: 'internal_error',
    });
    apiMocks.listSavedResources
      .mockRejectedValueOnce(failure)
      .mockRejectedValueOnce(failure)
      .mockResolvedValueOnce(makeSavedList([savedBook], { limit: 20 }));

    renderPage();

    expect(await screen.findByText("We couldn't load your saved library")).toBeInTheDocument();
    expect(screen.getByText('Saved library is temporarily unavailable.')).toBeInTheDocument();
    expect(apiMocks.listSavedResources).toHaveBeenCalledTimes(2);

    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('Clean Code')).toBeInTheDocument();
    expect(apiMocks.listSavedResources).toHaveBeenCalledTimes(3);
  });

  it('opens saved book details and keeps the saved state from the saved library', async () => {
    const user = userEvent.setup();
    const savedBook = makeSavedBook({ description: 'Saved description from provider.' });
    apiMocks.listSavedResources.mockResolvedValue(makeSavedList([savedBook], { limit: 20 }));
    apiMocks.getBook.mockResolvedValue(savedBook);

    renderPage();
    await screen.findByText('Clean Code');

    await user.click(screen.getByRole('button', { name: 'View details for Clean Code' }));
    const dialog = await screen.findByRole('dialog', { name: 'Clean Code' });
    expect(apiMocks.getBook).toHaveBeenCalledWith(
      'test-token',
      'google_books',
      'gb-1',
      expect.anything(),
    );
    expect(within(dialog).getByText('Saved description from provider.')).toBeInTheDocument();
    expect(
      within(dialog).getByRole('button', { name: 'Remove Clean Code from saved' }),
    ).toBeInTheDocument();
    expect(
      within(dialog).getByRole('link', { name: 'Open Clean Code in Google Books' }),
    ).toBeInTheDocument();
  });
});
