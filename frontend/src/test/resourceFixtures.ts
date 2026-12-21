import type {
  BookOut,
  BookSearchResponse,
  RecommendationActivity,
  RecommendationsResponse,
  RecommendedBook,
  RecommendedVideo,
  ResourceHistoryItem,
  SavedBook,
  SavedVideo,
  VideoOut,
  VideoSearchResponse,
} from '@/types/api';

export function makeBook(overrides: Partial<BookOut> = {}): BookOut {
  return {
    provider: 'google_books',
    provider_id: 'gb-1',
    title: 'Clean Code',
    authors: ['Robert C. Martin'],
    description: 'A handbook of agile software craftsmanship.',
    cover_url: 'https://books.google.com/books/content?id=gb-1',
    publisher: 'Prentice Hall',
    published_date: '2008-08-01',
    isbn_10: '0132350882',
    isbn_13: '9780132350884',
    language: 'en',
    subjects: ['Software engineering', 'Programming'],
    provider_url: 'https://books.google.com/books?id=gb-1',
    attribution: 'Google Books',
    ...overrides,
  };
}

export function makeSavedBook(overrides: Partial<SavedBook> = {}): SavedBook {
  const base = makeBook();
  return {
    ...base,
    id: 'saved-book-1',
    resource_type: 'book',
    created_at: '2026-12-20T10:00:00Z',
    updated_at: '2026-12-20T10:00:00Z',
    ...overrides,
  };
}

export function makeBookSearch(
  items: BookOut[],
  overrides: Partial<BookSearchResponse> = {},
): BookSearchResponse {
  const limit = overrides.limit ?? 12;
  return {
    query: overrides.query ?? 'python',
    provider: overrides.provider ?? 'google_books',
    provider_name: overrides.provider_name ?? 'Google Books',
    attribution: overrides.attribution ?? 'Google Books',
    items,
    total: overrides.total ?? items.length,
    limit,
    offset: overrides.offset ?? 0,
    next_offset: overrides.next_offset ?? null,
  };
}

export function makeVideo(overrides: Partial<VideoOut> = {}): VideoOut {
  return {
    provider: 'youtube',
    provider_id: 'abc123XYZ',
    title: 'Python Basics',
    description: 'Learn Python fundamentals with clear examples.',
    channel_id: 'chan-1',
    channel_title: 'Learn Python',
    channel_url: 'https://www.youtube.com/channel/chan-1',
    thumbnail_url: 'https://i.ytimg.com/vi/abc123XYZ/hqdefault.jpg',
    published_at: '2026-01-15T12:00:00Z',
    duration_iso8601: 'PT12M34S',
    duration_seconds: 754,
    video_url: 'https://www.youtube.com/watch?v=abc123XYZ',
    attribution: 'YouTube',
    ...overrides,
  };
}

export function makeSavedVideo(overrides: Partial<SavedVideo> = {}): SavedVideo {
  const base = makeVideo();
  return {
    ...base,
    id: 'saved-video-1',
    resource_type: 'video',
    created_at: '2026-12-20T10:00:00Z',
    updated_at: '2026-12-20T10:00:00Z',
    ...overrides,
  };
}

export function makeVideoSearch(
  items: VideoOut[],
  overrides: Partial<VideoSearchResponse> = {},
): VideoSearchResponse {
  const limit = overrides.limit ?? 12;
  return {
    query: overrides.query ?? 'python',
    provider: 'youtube',
    provider_name: overrides.provider_name ?? 'YouTube',
    attribution: overrides.attribution ?? 'YouTube',
    items,
    total: overrides.total ?? items.length,
    limit,
    page_token: overrides.page_token ?? null,
    next_page_token: overrides.next_page_token ?? null,
  };
}

export function makeRecommendations(
  overrides: Partial<RecommendationsResponse> = {},
): RecommendationsResponse {
  return {
    media_type: overrides.media_type ?? 'books',
    limit: overrides.limit ?? 6,
    interests: overrides.interests ?? ['programming'],
    basis: overrides.basis ?? ['interest:programming', 'saved: Clean Code'],
    activity: overrides.activity ?? [
      {
        kind: 'saved',
        label: 'Saved book: Clean Code',
        resource_type: 'book',
        provider: 'google_books',
        provider_id: 'gb-1',
      },
    ],
    books: overrides.books ?? [],
    videos: overrides.videos ?? [],
    message: overrides.message ?? null,
  };
}

export function makeRecommendedBook(
  overrides: Partial<RecommendedBook> = {},
): RecommendedBook {
  const base = makeBook();
  return {
    ...base,
    score: 3.25,
    matched_interests: ['programming'],
    matched_activity: ['saved: Clean Code'],
    matched_terms: ['python'],
    score_breakdown: {
      interests: 1.5,
      programme: 0.5,
      activity: 1.5,
      recurring_topics: 0,
      viewed_penalty: 0,
      diversity_penalty: 0,
    },
    previously_viewed: false,
    reason: 'Matches your interests: programming',
    ...overrides,
  };
}

export function makeRecommendedVideo(
  overrides: Partial<RecommendedVideo> = {},
): RecommendedVideo {
  const base = makeVideo();
  return {
    ...base,
    score: 3.0,
    matched_interests: ['programming'],
    matched_activity: ['viewed: Python Basics'],
    matched_terms: ['python'],
    score_breakdown: {
      interests: 1.5,
      programme: 0.5,
      activity: 1.25,
      recurring_topics: 0,
      viewed_penalty: -0.25,
      diversity_penalty: 0,
    },
    previously_viewed: true,
    reason: 'Recurring topic in your activity: python',
    ...overrides,
  };
}

export function makeHistoryItem(
  overrides: Partial<ResourceHistoryItem> = {},
): ResourceHistoryItem {
  return {
    id: 'hist-1',
    resource_type: 'book',
    provider: 'google_books',
    provider_id: 'gb-1',
    action: 'viewed',
    query: null,
    created_at: '2026-12-20T11:30:00Z',
    ...overrides,
  };
}

export function makeSavedList<T>(items: T[], overrides: Partial<{ total: number; limit: number; offset: number }> = {}) {
  return {
    items,
    total: overrides.total ?? items.length,
    limit: overrides.limit ?? 20,
    offset: overrides.offset ?? 0,
  };
}

export function makeHistoryList(
  items: ResourceHistoryItem[],
  overrides: Partial<{ total: number; limit: number; offset: number }> = {},
) {
  return {
    items,
    total: overrides.total ?? items.length,
    limit: overrides.limit ?? 20,
    offset: overrides.offset ?? 0,
  };
}

export function makeActivity(overrides: Partial<RecommendationActivity> = {}): RecommendationActivity {
  return {
    kind: 'searched',
    label: 'Searched: python',
    resource_type: 'book',
    provider: 'google_books',
    provider_id: null,
    ...overrides,
  };
}
