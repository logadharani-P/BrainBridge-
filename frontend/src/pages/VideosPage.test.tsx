import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ToastProvider } from '@/context/ToastContext';
import { VideosPage } from '@/pages/VideosPage';
import { ApiError } from '@/services/api';
import {
  makeRecommendations,
  makeRecommendedVideo,
  makeSavedList,
  makeSavedVideo,
  makeVideo,
  makeVideoSearch,
} from '@/test/resourceFixtures';

const apiMocks = vi.hoisted(() => ({
  searchVideos: vi.fn(),
  getVideo: vi.fn(),
  saveVideo: vi.fn(),
  unsaveVideo: vi.fn(),
  listSavedResources: vi.fn(),
  getRecommendations: vi.fn(),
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
    <MemoryRouter initialEntries={['/videos']}>
      <ToastProvider>
        <QueryClientProvider client={queryClient}>
          <VideosPage />
        </QueryClientProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  Object.values(apiMocks).forEach((mock) => mock.mockReset());
  apiMocks.listSavedResources.mockResolvedValue(makeSavedList([], { limit: 50 }));
  apiMocks.getRecommendations.mockResolvedValue(
    makeRecommendations({ media_type: 'videos', books: [], videos: [] }),
  );
  apiMocks.searchVideos.mockResolvedValue(makeVideoSearch([]));
  apiMocks.getVideo.mockImplementation((_token: string, id: string) =>
    Promise.resolve(makeVideo({ provider_id: id })),
  );
  apiMocks.saveVideo.mockResolvedValue(makeSavedVideo());
  apiMocks.unsaveVideo.mockResolvedValue(undefined);
});

describe('VideosPage', () => {
  it('shows recommendations with real video metadata, explanation and activity signals', async () => {
    const recommended = makeRecommendedVideo({
      provider_id: 'rec-vid-1',
      title: 'Python Functions Explained',
      reason: 'Recurring topic in your activity: python',
      previously_viewed: true,
    });
    apiMocks.getRecommendations.mockResolvedValue(
      makeRecommendations({
        media_type: 'videos',
        books: [],
        videos: [recommended],
        basis: ['interest:programming', 'viewed: Python Basics'],
        activity: [
          {
            kind: 'viewed',
            label: 'Viewed video: Python Basics',
            resource_type: 'video',
            provider: 'youtube',
            provider_id: 'abc123XYZ',
          },
        ],
      }),
    );

    renderPage();

    expect(
      screen.getByRole('heading', { name: 'Learn Through Videos' }),
    ).toBeInTheDocument();
    expect(await screen.findByText('Find a video to learn from')).toBeInTheDocument();
    expect(
      await screen.findByRole('heading', { name: 'Recommended videos for you' }),
    ).toBeInTheDocument();
    expect(apiMocks.getRecommendations).toHaveBeenCalledWith(
      'test-token',
      { media_type: 'videos', book_provider: undefined, limit: 6 },
      expect.anything(),
    );

    expect(await screen.findByText('Python Functions Explained')).toBeInTheDocument();
    expect(screen.getByText('Learn Python')).toBeInTheDocument();
    expect(screen.getByText(/Published .*2026/)).toBeInTheDocument();
    expect(screen.getByText('12:34')).toBeInTheDocument();
    expect(screen.getByText('Learn Python fundamentals with clear examples.')).toBeInTheDocument();
    expect(screen.getByText('YouTube')).toBeInTheDocument();
    expect(
      screen.getByRole('img', { name: 'Thumbnail for Python Functions Explained' }),
    ).toBeInTheDocument();
    expect(screen.getByText('Recurring topic in your activity: python')).toBeInTheDocument();
    expect(screen.getByText('Viewed before')).toBeInTheDocument();
    expect(screen.getByText('Interest: programming')).toBeInTheDocument();
    expect(screen.getByText('Viewed resource: Python Basics')).toBeInTheDocument();
    expect(screen.getByText('Viewed video: Python Basics')).toBeInTheDocument();
    const link = screen.getByRole('link', {
      name: 'Open Python Functions Explained on YouTube',
    });
    expect(link).toHaveAttribute('href', 'https://www.youtube.com/watch?v=abc123XYZ');
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
  });

  it('shows loading then searches videos, paginates with page tokens and stops on a repeated token', async () => {
    const user = userEvent.setup();
    const first = makeVideo({ provider_id: 'v1', title: 'Video One' });
    const second = makeVideo({
      provider_id: 'v2',
      title: 'Video Two',
      channel_title: null,
      published_at: null,
      duration_seconds: null,
      thumbnail_url: null,
    });

    let resolveFirst!: (value: ReturnType<typeof makeVideoSearch>) => void;
    const firstPage = new Promise<ReturnType<typeof makeVideoSearch>>((resolve) => {
      resolveFirst = resolve;
    });
    apiMocks.searchVideos.mockImplementation(
      (_token: string, params: { page_token?: string }) => {
        if (params.page_token === 'tok-2') {
          return Promise.resolve(
            makeVideoSearch([second], {
              total: 5,
              page_token: 'tok-2',
              // Repeats the current token: the client must not loop forever.
              next_page_token: 'tok-2',
            }),
          );
        }
        return firstPage;
      },
    );

    renderPage();
    await screen.findByText('Find a video to learn from');

    await user.type(screen.getByLabelText('Search videos'), 'python{enter}');
    expect(searchVideosCalledWithInitial());
    expect(screen.getByText('Loading videos…')).toBeInTheDocument();

    resolveFirst(
      makeVideoSearch([first], {
        total: 5,
        page_token: null,
        next_page_token: 'tok-2',
      }),
    );

    expect(await screen.findByText('Video One')).toBeInTheDocument();
    expect(screen.getByText('Showing 1 of 5 videos')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Load more' }));
    await waitFor(() => {
      expect(apiMocks.searchVideos).toHaveBeenCalledWith(
        'test-token',
        { q: 'python', limit: 12, page_token: 'tok-2' },
        expect.anything(),
      );
    });
    expect(await screen.findByText('Video Two')).toBeInTheDocument();
    expect(screen.getByText('Showing 2 of 5 videos')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Load more' })).not.toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent("You've reached the end of the results.");
    expect(screen.queryAllByTestId('resource-card-skeleton')).toHaveLength(0);
    expect(screen.getByText('Channel not listed by the source')).toBeInTheDocument();
    expect(screen.getByText('Publication date not listed by the source')).toBeInTheDocument();
    expect(
      screen.getByRole('img', { name: 'Thumbnail unavailable for Video Two' }),
    ).toBeInTheDocument();
    expect(apiMocks.searchVideos).toHaveBeenCalledTimes(2);
  });

  it('shows an empty result state when no videos match', async () => {
    const user = userEvent.setup();
    apiMocks.searchVideos.mockResolvedValue(makeVideoSearch([]));

    renderPage();
    await screen.findByText('Find a video to learn from');
    await user.type(screen.getByLabelText('Search videos'), 'zzz{enter}');

    expect(await screen.findByText('No videos found for “zzz”')).toBeInTheDocument();
  });

  it('saves and unsaves a video through the backend', async () => {
    const user = userEvent.setup();
    const video = makeVideo();
    const saved = makeSavedVideo({ id: 'saved-video-9' });
    apiMocks.searchVideos.mockResolvedValue(makeVideoSearch([video]));
    apiMocks.listSavedResources
      .mockResolvedValueOnce(makeSavedList([], { limit: 50 }))
      .mockResolvedValueOnce(makeSavedList([saved], { limit: 50 }))
      .mockResolvedValue(makeSavedList([], { limit: 50 }));
    apiMocks.saveVideo.mockResolvedValue(saved);

    renderPage();
    await screen.findByText('Find a video to learn from');
    await user.type(screen.getByLabelText('Search videos'), 'python{enter}');
    await screen.findByText('Python Basics');

    await user.click(screen.getByRole('button', { name: 'Save Python Basics' }));
    await waitFor(() => {
      expect(apiMocks.saveVideo).toHaveBeenCalledWith('test-token', 'abc123XYZ');
    });
    expect(
      await screen.findByRole('button', { name: 'Remove Python Basics from saved' }),
    ).toBeInTheDocument();
    await waitFor(() => expect(apiMocks.listSavedResources).toHaveBeenCalledTimes(2));

    await user.click(
      screen.getByRole('button', { name: 'Remove Python Basics from saved' }),
    );
    await waitFor(() => {
      expect(apiMocks.unsaveVideo).toHaveBeenCalledWith('test-token', 'saved-video-9');
    });
    expect(await screen.findByRole('button', { name: 'Save Python Basics' })).toBeInTheDocument();
  });

  it('opens video details with metadata and only links supplied safe provider URLs', async () => {
    const user = userEvent.setup();
    const video = makeVideo();
    const unsafeVideo = makeVideo({
      provider_id: 'unsafe1',
      title: 'Unsafe Link Video',
      video_url: 'javascript:alert(1)',
    });
    apiMocks.searchVideos.mockResolvedValue(makeVideoSearch([video, unsafeVideo]));
    apiMocks.getVideo.mockImplementation((_token: string, id: string) =>
      Promise.resolve(id === 'unsafe1' ? unsafeVideo : video),
    );

    renderPage();
    await screen.findByText('Find a video to learn from');
    await user.type(screen.getByLabelText('Search videos'), 'python{enter}');
    await screen.findByText('Python Basics');

    expect(
      screen.queryByRole('link', { name: 'Open Unsafe Link Video on YouTube' }),
    ).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'View details for Python Basics' }));
    const dialog = await screen.findByRole('dialog', { name: 'Python Basics' });
    expect(dialog).toHaveAttribute('aria-modal', 'true');
    expect(apiMocks.getVideo).toHaveBeenCalledWith(
      'test-token',
      'abc123XYZ',
      expect.anything(),
    );
    const scoped = within(dialog);
    expect(scoped.getByText('Learn Python')).toBeInTheDocument();
    expect(scoped.getByText('12:34')).toBeInTheDocument();
    expect(scoped.getByText(/2026/)).toBeInTheDocument();
    expect(scoped.getByText('Learn Python fundamentals with clear examples.')).toBeInTheDocument();
    expect(scoped.getByText('Metadata source: YouTube')).toBeInTheDocument();
    const link = scoped.getByRole('link', { name: 'Open Python Basics on YouTube' });
    expect(link).toHaveAttribute('href', 'https://www.youtube.com/watch?v=abc123XYZ');

    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('shows a provider-unavailable error with retry when search fails', async () => {
    const user = userEvent.setup();
    const providerError = new ApiError(
      'YouTube Data API is temporarily unavailable. Please try again later.',
      { status: 502, code: 'resource_provider_unavailable' },
    );
    apiMocks.searchVideos
      .mockRejectedValueOnce(providerError)
      .mockRejectedValueOnce(providerError)
      .mockResolvedValueOnce(makeVideoSearch([makeVideo()]));

    renderPage();
    await screen.findByText('Find a video to learn from');
    await user.type(screen.getByLabelText('Search videos'), 'python{enter}');

    expect(await screen.findByText('Resource provider unavailable')).toBeInTheDocument();
    expect(
      screen.getByText('YouTube Data API is temporarily unavailable. Please try again later.'),
    ).toBeInTheDocument();
    expect(apiMocks.searchVideos).toHaveBeenCalledTimes(2);

    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('Python Basics')).toBeInTheDocument();
    expect(apiMocks.searchVideos).toHaveBeenCalledTimes(3);
  });
});

function searchVideosCalledWithInitial() {
  expect(apiMocks.searchVideos).toHaveBeenCalledWith(
    'test-token',
    { q: 'python', limit: 12, page_token: undefined },
    expect.anything(),
  );
}
