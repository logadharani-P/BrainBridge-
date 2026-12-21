import { ApiError } from '@/services/api';
import type {
  BookOut,
  BookProvider,
  HistoryAction,
  ResourceType,
  SavedBook,
  SavedResource,
  SavedVideo,
  VideoOut,
} from '@/types/api';

export const BOOK_PROVIDER_OPTIONS: readonly { value: BookProvider; label: string }[] = [
  { value: 'google_books', label: 'Google Books' },
  { value: 'open_library', label: 'Open Library' },
];

const PROVIDER_LABELS: Record<string, string> = {
  google_books: 'Google Books',
  open_library: 'Open Library',
  youtube: 'YouTube',
};

export function providerLabel(provider: string): string {
  return PROVIDER_LABELS[provider] ?? provider;
}

export function bookProviderLabel(provider: BookProvider): string {
  return PROVIDER_LABELS[provider] ?? provider;
}

export const HISTORY_ACTION_LABELS: Record<HistoryAction, string> = {
  searched: 'Searched',
  viewed: 'Viewed',
  saved: 'Saved',
  unsaved: 'Removed from saved',
};

export const HISTORY_ACTION_TONES: Record<
  HistoryAction,
  'neutral' | 'primary' | 'success' | 'warning'
> = {
  searched: 'neutral',
  viewed: 'primary',
  saved: 'success',
  unsaved: 'warning',
};

export function resourceTypeLabel(resourceType: ResourceType): string {
  return resourceType === 'book' ? 'Book' : 'Video';
}

/** Only render links/images supplied by a provider when they are http(s). */
export function safeHttpUrl(value: string | null | undefined): string | null {
  if (!value) return null;
  const trimmed = value.trim();
  if (!trimmed) return null;
  try {
    const url = new URL(trimmed);
    if (url.protocol !== 'http:' && url.protocol !== 'https:') return null;
    return trimmed;
  } catch {
    return null;
  }
}

export function resourceErrorMessage(
  error: unknown,
  fallback = 'Something went wrong. Please try again.',
): string {
  if (error instanceof ApiError) {
    if (error.status === 401) {
      return 'Your session has expired. Sign in again to continue.';
    }
    return error.message || fallback;
  }
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

export function resourceErrorTitle(error: unknown, fallback: string): string {
  if (error instanceof ApiError) {
    if (error.status === 401) {
      return 'Your session has expired';
    }
    if (error.status === 429) {
      return 'Too many requests';
    }
    if (
      error.status === 502 ||
      error.status === 503 ||
      /unavailable|configuration_required/.test(error.code)
    ) {
      return 'Resource provider unavailable';
    }
  }
  return fallback;
}

export function formatDateTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
}

export function formatPublishedDate(iso: string | null): string | null {
  if (!iso) return null;
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  return date.toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  });
}

export function formatDuration(seconds: number | null): string | null {
  if (seconds == null || !Number.isFinite(seconds) || seconds < 0) return null;
  const total = Math.floor(seconds);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  const pad = (value: number) => String(value).padStart(2, '0');
  if (hours > 0) return `${hours}:${pad(minutes)}:${pad(secs)}`;
  return `${minutes}:${pad(secs)}`;
}

export function savedResourceKey(
  resourceType: ResourceType,
  provider: string,
  providerId: string,
): string {
  return `${resourceType}|${provider}|${providerId}`;
}

export function buildSavedIndex(
  items: readonly SavedResource[],
): Map<string, SavedResource> {
  const index = new Map<string, SavedResource>();
  for (const item of items) {
    index.set(savedResourceKey(item.resource_type, item.provider, item.provider_id), item);
  }
  return index;
}

export function savedForBook(
  index: Map<string, SavedResource>,
  book: BookOut,
): SavedBook | undefined {
  const item = index.get(savedResourceKey('book', book.provider, book.provider_id));
  return item?.resource_type === 'book' ? item : undefined;
}

export function savedForVideo(
  index: Map<string, SavedResource>,
  video: VideoOut,
): SavedVideo | undefined {
  const item = index.get(savedResourceKey('video', video.provider, video.provider_id));
  return item?.resource_type === 'video' ? item : undefined;
}

export function uniqueByKey<T>(items: readonly T[], key: (item: T) => string): T[] {
  const seen = new Set<string>();
  const result: T[] = [];
  for (const item of items) {
    const value = key(item);
    if (seen.has(value)) continue;
    seen.add(value);
    result.push(item);
  }
  return result;
}

export function formatBasisLabel(value: string): string {
  const separator = value.indexOf(':');
  if (separator === -1) return value;
  const kind = value.slice(0, separator).trim().toLowerCase();
  const rest = value.slice(separator + 1).trim();
  if (!rest) return value;
  const labels: Record<string, string> = {
    interest: 'Interest',
    programme: 'Programme',
    saved: 'Saved resource',
    viewed: 'Viewed resource',
    searched: 'Search history',
  };
  return `${labels[kind] ?? kind}: ${rest}`;
}

export function bookAttribution(book: BookOut): string | null {
  const attribution = book.attribution.trim();
  return attribution || null;
}

export function bookAuthorsLabel(book: BookOut): string | null {
  const authors = book.authors.map((author) => author.trim()).filter(Boolean);
  return authors.length > 0 ? authors.join(', ') : null;
}

export function hasBookSubjects(book: BookOut): boolean {
  return book.subjects.some((subject) => subject.trim().length > 0);
}
