import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ToastProvider } from '@/context/ToastContext';
import { BooksPage } from '@/pages/BooksPage';
import { ApiError } from '@/services/api';
import {
  makeBook,
  makeBookSearch,
  makeRecommendations,
  makeRecommendedBook,
  makeSavedBook,
  makeSavedList,
} from '@/test/resourceFixtures';

const apiMocks = vi.hoisted(() => ({
  searchBooks: vi.fn(),
  getBook: vi.fn(),
  saveBook: vi.fn(),
  unsaveBook: vi.fn(),
  listSavedResources: vi.fn(),
  getRecommendations: vi.fn(),
  listResourceHistory: vi.fn(),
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
    <MemoryRouter initialEntries={['/books']}>
      <ToastProvider>
        <QueryClientProvider client={queryClient}>
          <BooksPage />
        </QueryClientProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  Object.values(apiMocks).forEach((mock) => mock.mockReset());
  apiMocks.listSavedResources.mockResolvedValue(makeSavedList([], { limit: 50 }));
  apiMocks.getRecommendations.mockResolvedValue(makeRecommendations({ books: [] }));
  apiMocks.searchBooks.mockResolvedValue(makeBookSearch([]));
  apiMocks.getBook.mockImplementation((_token: string, provider: string, id: string) =>
    Promise.resolve(
      makeBook({ provider: provider as 'google_books' | 'open_library', provider_id: id }),
    ),
  );
  apiMocks.saveBook.mockResolvedValue(makeSavedBook());
  apiMocks.unsaveBook.mockResolvedValue(undefined);
  apiMocks.listResourceHistory.mockResolvedValue({
    items: [],
    total: 0,
    limit: 20,
    offset: 0,
  });
});

describe('BooksPage', () => {
  it('shows the initial empty state and transparent recommendations with real metadata', async () => {
    const recommended = makeRecommendedBook({
      provider_id: 'rec-1',
      title: 'Programming in Python',
      cover_url: null,
      reason: 'Matches your interests: programming',
      previously_viewed: true,
    });
    apiMocks.getRecommendations.mockResolvedValue(
      makeRecommendations({
        books: [recommended],
        basis: ['interest:programming', 'saved: Clean Code', 'searched: python'],
        activity: [],
      }),
    );

    renderPage();

    expect(screen.getByRole('heading', { name: 'Discover Books' })).toBeInTheDocument();
    expect(await screen.findByText('Find your next study read')).toBeInTheDocument();

    expect(
      await screen.findByRole('heading', { name: 'Recommended books for you' }),
    ).toBeInTheDocument();
    expect(apiMocks.getRecommendations).toHaveBeenCalledWith(
      'test-token',
      { media_type: 'books', book_provider: 'google_books', limit: 6 },
      expect.anything(),
    );
    expect(await screen.findByText('Programming in Python')).toBeInTheDocument();
    expect(screen.getByText('Interest: programming')).toBeInTheDocument();
    expect(screen.getByText('Saved resource: Clean Code')).toBeInTheDocument();
    expect(screen.getByText('Search history: python')).toBeInTheDocument();
    expect(screen.getByText('Matches your interests: programming')).toBeInTheDocument();
    expect(screen.getByText('You viewed this resource before.')).toBeInTheDocument();
    expect(
      screen.getByRole('img', { name: 'No cover available for Programming in Python' }),
    ).toBeInTheDocument();
  });

  it('searches with the selected provider, debounces typing, paginates and deduplicates results', async () => {
    const user = userEvent.setup();
    const bookA = makeBook({ provider_id: 'a', title: 'Book A' });
    const bookB = makeBook({ provider_id: 'b', title: 'Book B', provider: 'open_library', provider_url: null, attribution: 'Open Library' });
    const bookC = makeBook({ provider_id: 'c', title: 'Book C' });
    apiMocks.searchBooks.mockImplementation((_token: string, params: { q: string; provider: string; offset?: number }) => {
      if (params.provider === 'open_library') {
        return Promise.resolve(
          makeBookSearch([bookB], {
            total: 1,
            offset: 0,
            provider: 'open_library',
            provider_name: 'Open Library',
            attribution: 'Open Library',
            next_offset: null,
          }),
        );
      }
      if (params.offset === 12) {
        return Promise.resolve(
          makeBookSearch([bookB, bookC], {
            total: 3,
            offset: 12,
            provider: 'google_books',
            next_offset: null,
          }),
        );
      }
      return Promise.resolve(
        makeBookSearch([bookA, bookB], {
          total: 3,
          offset: 0,
          provider: 'google_books',
          next_offset: 12,
        }),
      );
    });

    renderPage();
    await screen.findByText('Find your next study read');

    const searchInput = screen.getByLabelText('Search books');
    await user.type(searchInput, 'python');
    expect(apiMocks.searchBooks).not.toHaveBeenCalled();

    await waitFor(
      () => {
        expect(apiMocks.searchBooks).toHaveBeenCalledTimes(1);
      },
      { timeout: 2500 },
    );

    expect(apiMocks.searchBooks).toHaveBeenCalledWith(
      'test-token',
      { q: 'python', provider: 'google_books', limit: 12, offset: 0 },
      expect.anything(),
    );
    expect(
      await screen.findByRole('heading', { name: 'Search results for “python”' }),
    ).toBeInTheDocument();
    expect(await screen.findByText('Book A')).toBeInTheDocument();
    expect(screen.getByText('Book B')).toBeInTheDocument();
    expect(screen.getByText('Showing 2 of 3 books')).toBeInTheDocument();
    expect(screen.getByText(/Source: Google Books/)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Load more' }));
    await waitFor(() => {
      expect(apiMocks.searchBooks).toHaveBeenCalledWith(
        'test-token',
        { q: 'python', provider: 'google_books', limit: 12, offset: 12 },
        expect.anything(),
      );
    });
    expect(await screen.findByText('Book C')).toBeInTheDocument();
    expect(screen.getAllByText('Book B')).toHaveLength(1);
    expect(screen.getByText('Showing 3 of 3 books')).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent("You've reached the end of the results.");

    // Switching the API-supported provider filter re-runs the query from offset 0.
    await user.selectOptions(screen.getByLabelText('Book source'), 'open_library');
    await waitFor(() => {
      expect(apiMocks.searchBooks).toHaveBeenCalledWith(
        'test-token',
        { q: 'python', provider: 'open_library', limit: 12, offset: 0 },
        expect.anything(),
      );
    });
    expect(await screen.findByText(/Source: Open Library/)).toBeInTheDocument();
  });

  it('submits immediately without waiting for the debounce and shows an empty result state', async () => {
    const user = userEvent.setup();
    apiMocks.searchBooks.mockResolvedValue(makeBookSearch([]));

    renderPage();
    await screen.findByText('Find your next study read');

    await user.type(screen.getByLabelText('Search books'), 'zzz{enter}');

    expect(apiMocks.searchBooks).toHaveBeenCalledTimes(1);
    expect(
      await screen.findByText('No books found for “zzz”'),
    ).toBeInTheDocument();
  });

  it('saves and unsaves a book with backend persistence and refreshes the library', async () => {
    const user = userEvent.setup();
    const book = makeBook({ cover_url: 'https://example.invalid/cover.jpg', description: 'Saved description' });
    const saved = makeSavedBook({ id: 'saved-book-9' });
    apiMocks.searchBooks.mockResolvedValue(makeBookSearch([book]));
    apiMocks.listSavedResources
      .mockResolvedValueOnce(makeSavedList([], { limit: 50 }))
      .mockResolvedValueOnce(makeSavedList([saved], { limit: 50 }))
      .mockResolvedValue(makeSavedList([], { limit: 50 }));
    apiMocks.saveBook.mockResolvedValue(saved);
    apiMocks.unsaveBook.mockResolvedValue(undefined);

    renderPage();
    await screen.findByText('Find your next study read');
    await user.type(screen.getByLabelText('Search books'), 'clean{enter}');
    await screen.findByText('Clean Code');

    await user.click(screen.getByRole('button', { name: 'Save Clean Code' }));
    await waitFor(() => {
      expect(apiMocks.saveBook).toHaveBeenCalledWith('test-token', {
        provider: 'google_books',
        provider_id: 'gb-1',
      });
    });
    expect(
      await screen.findByRole('button', { name: 'Remove Clean Code from saved' }),
    ).toBeInTheDocument();
    await waitFor(() => expect(apiMocks.listSavedResources).toHaveBeenCalledTimes(2));

    await user.click(screen.getByRole('button', { name: 'Remove Clean Code from saved' }));
    await waitFor(() => {
      expect(apiMocks.unsaveBook).toHaveBeenCalledWith('test-token', 'saved-book-9');
    });
    expect(await screen.findByRole('button', { name: 'Save Clean Code' })).toBeInTheDocument();
  });

  it('opens book details with full metadata, restores focus and closes with Escape', async () => {
    const user = userEvent.setup();
    const book = makeBook();
    apiMocks.searchBooks.mockResolvedValue(makeBookSearch([book]));
    apiMocks.getBook.mockResolvedValue(book);

    renderPage();
    await screen.findByText('Find your next study read');
    await user.type(screen.getByLabelText('Search books'), 'clean{enter}');
    await screen.findByText('Clean Code');

    const detailsButton = screen.getByRole('button', { name: 'View details for Clean Code' });
    await user.click(detailsButton);

    const dialog = await screen.findByRole('dialog', { name: 'Clean Code' });
    expect(dialog).toHaveAttribute('aria-modal', 'true');
    expect(apiMocks.getBook).toHaveBeenCalledWith(
      'test-token',
      'google_books',
      'gb-1',
      expect.anything(),
    );

    const scoped = within(dialog);
    expect(scoped.getByText('Robert C. Martin')).toBeInTheDocument();
    expect(scoped.getByText('Prentice Hall')).toBeInTheDocument();
    expect(scoped.getByText('2008-08-01')).toBeInTheDocument();
    expect(scoped.getByText('ISBN-10')).toBeInTheDocument();
    expect(scoped.getByText('0132350882')).toBeInTheDocument();
    expect(scoped.getByText('ISBN-13')).toBeInTheDocument();
    expect(scoped.getByText('9780132350884')).toBeInTheDocument();
    expect(scoped.getByText('en')).toBeInTheDocument();
    expect(scoped.getByText('Software engineering')).toBeInTheDocument();
    expect(scoped.getByText('A handbook of agile software craftsmanship.')).toBeInTheDocument();
    expect(scoped.getByText('Metadata source: Google Books')).toBeInTheDocument();
    const providerLink = scoped.getByRole('link', { name: 'Open Clean Code in Google Books' });
    expect(providerLink).toHaveAttribute('href', 'https://books.google.com/books?id=gb-1');
    expect(providerLink).toHaveAttribute('target', '_blank');
    expect(providerLink).toHaveAttribute('rel', 'noopener noreferrer');

    await waitFor(() => expect(dialog.contains(document.activeElement)).toBe(true));

    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(detailsButton).toHaveFocus();
  });

  it('shows a provider-unavailable error inside details and retries without losing saved metadata', async () => {
    const user = userEvent.setup();
    const book = makeBook({ publisher: 'Initial Publisher' });
    const refreshed = makeBook({ publisher: 'Fresh Provider Publisher' });
    apiMocks.searchBooks.mockResolvedValue(makeBookSearch([book]));
    apiMocks.getBook
      .mockRejectedValueOnce(
        new ApiError('Open Library is temporarily unavailable.', {
          status: 502,
          code: 'resource_provider_unavailable',
        }),
      )
      .mockRejectedValueOnce(
        new ApiError('Open Library is temporarily unavailable.', {
          status: 502,
          code: 'resource_provider_unavailable',
        }),
      )
      .mockResolvedValueOnce(refreshed);

    renderPage();
    await screen.findByText('Find your next study read');
    await user.type(screen.getByLabelText('Search books'), 'clean{enter}');
    await screen.findByText('Clean Code');

    await user.click(screen.getByRole('button', { name: 'View details for Clean Code' }));
    const dialog = await screen.findByRole('dialog', { name: 'Clean Code' });
    expect(await within(dialog).findByText('Resource provider unavailable')).toBeInTheDocument();
    expect(
      within(dialog).getByText('Open Library is temporarily unavailable.'),
    ).toBeInTheDocument();
    expect(within(dialog).getByText('Initial Publisher')).toBeInTheDocument();

    await user.click(within(dialog).getByRole('button', { name: 'Try again' }));
    await waitFor(() => expect(apiMocks.getBook).toHaveBeenCalledTimes(3));
    expect(await within(dialog).findByText('Fresh Provider Publisher')).toBeInTheDocument();
  });

  it('shows an auth-expiry error with retry when the session has expired', async () => {
    const user = userEvent.setup();
    apiMocks.searchBooks
      .mockRejectedValueOnce(
        new ApiError('Authentication required.', {
          status: 401,
          code: 'not_authenticated',
        }),
      )
      .mockResolvedValueOnce(makeBookSearch([makeBook()]));

    renderPage();
    await screen.findByText('Find your next study read');
    await user.type(screen.getByLabelText('Search books'), 'clean{enter}');

    expect(await screen.findByText('Your session has expired')).toBeInTheDocument();
    expect(
      screen.getByText('Your session has expired. Sign in again to continue.'),
    ).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('Clean Code')).toBeInTheDocument();
    expect(apiMocks.searchBooks).toHaveBeenCalledTimes(2);
  });
});
