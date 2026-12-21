import { useEffect, useId, useRef } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { ExternalLink, X } from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { ErrorState } from '@/components/common/ErrorState';
import { Spinner } from '@/components/common/Spinner';
import { ResourceImage } from '@/components/resources/ResourceImage';
import { ResourceSaveButton } from '@/components/resources/ResourceSaveButton';
import { useAuth } from '@/context/AuthContext';
import {
  useBookDetail,
  useVideoDetail,
} from '@/hooks/useResources';
import type {
  BookOut,
  BookProvider,
  SavedBook,
  SavedVideo,
  VideoOut,
} from '@/types/api';
import {
  bookAttribution,
  bookAuthorsLabel,
  formatDuration,
  formatPublishedDate,
  providerLabel,
  resourceErrorMessage,
  resourceErrorTitle,
  safeHttpUrl,
} from '@/utils/resources';

export type ResourceDetailTarget =
  | {
      kind: 'book';
      provider: BookProvider;
      providerId: string;
      initial?: BookOut;
    }
  | {
      kind: 'video';
      videoId: string;
      initial?: VideoOut;
    };

interface ResourceDetailsDialogProps {
  target: ResourceDetailTarget;
  saved?: SavedBook | SavedVideo;
  onClose: () => void;
}

export function ResourceDetailsDialog({
  target,
  saved,
  onClose,
}: ResourceDetailsDialogProps) {
  const titleId = useId();
  const queryClient = useQueryClient();
  const { userId } = useAuth();
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const onCloseRef = useRef(onClose);

  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    previousFocusRef.current =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const originalOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const focusTimer = window.setTimeout(() => dialogRef.current?.focus(), 0);

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onCloseRef.current();
        return;
      }
      if (event.key !== 'Tab') return;
      const dialog = dialogRef.current;
      if (!dialog) return;
      const focusable = Array.from(
        dialog.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
        ),
      );
      if (focusable.length === 0) {
        event.preventDefault();
        dialog.focus();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const active = document.activeElement;
      if (event.shiftKey) {
        if (active === first || active === dialog || !dialog.contains(active)) {
          event.preventDefault();
          last.focus();
        }
      } else if (active === last || !dialog.contains(active)) {
        event.preventDefault();
        first.focus();
      }
    };

    document.addEventListener('keydown', handleKeyDown);
    return () => {
      window.clearTimeout(focusTimer);
      document.removeEventListener('keydown', handleKeyDown);
      document.body.style.overflow = originalOverflow;
      previousFocusRef.current?.focus?.();
    };
  }, []);

  const bookQuery = useBookDetail(
    target.kind === 'book' ? target.provider : null,
    target.kind === 'book' ? target.providerId : null,
    target.kind === 'book',
  );
  const videoQuery = useVideoDetail(
    target.kind === 'video' ? target.videoId : null,
    target.kind === 'video',
  );

  const book =
    target.kind === 'book' ? (bookQuery.data ?? target.initial ?? null) : null;
  const video =
    target.kind === 'video' ? (videoQuery.data ?? target.initial ?? null) : null;
  const activeQuery = target.kind === 'book' ? bookQuery : videoQuery;
  const resource = book ?? video;
  const displayTitle = resource?.title ?? (target.kind === 'book' ? 'Book details' : 'Video details');
  const loadingWithoutData = activeQuery.isLoading && !resource;
  const refreshingWithData = activeQuery.isLoading && Boolean(resource);
  const error = activeQuery.error;
  const retry = () => void activeQuery.refetch();

  // The detail GET records a real "viewed" history entry server-side. Refresh
  // history and recommendation caches so the UI reflects that activity.
  const detailLoadedAt = activeQuery.isSuccess ? activeQuery.dataUpdatedAt : 0;
  const targetKey =
    target.kind === 'book'
      ? `book:${target.provider}:${target.providerId}`
      : `video:${target.videoId}`;

  useEffect(() => {
    if (!detailLoadedAt || !userId) return;
    void queryClient.invalidateQueries({ queryKey: ['resources', userId, 'history'] });
    void queryClient.invalidateQueries({
      queryKey: ['resources', userId, 'recommendations'],
    });
  }, [detailLoadedAt, targetKey, queryClient, userId]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-950/50 p-4 sm:items-center sm:p-6"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className="surface-card relative my-auto w-full max-w-2xl outline-none"
      >
        <div className="flex items-start justify-between gap-3 border-b border-border px-5 py-4">
          <h2
            id={titleId}
            className="min-w-0 break-words text-base font-semibold text-fg sm:text-lg"
          >
            {displayTitle}
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-border bg-card text-muted transition-colors hover:bg-surface hover:text-fg"
            aria-label="Close details"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <div className="p-5">
          {loadingWithoutData ? (
            <div
              className="flex min-h-[220px] flex-col items-center justify-center gap-3"
              role="status"
              aria-live="polite"
            >
              <Spinner className="h-6 w-6" />
              <p className="text-sm text-muted">
                {target.kind === 'book' ? 'Loading book details…' : 'Loading video details…'}
              </p>
            </div>
          ) : activeQuery.isError && !resource ? (
            <ErrorState
              title={resourceErrorTitle(
                error,
                target.kind === 'book'
                  ? "We couldn't load this book's details"
                  : "We couldn't load this video's details",
              )}
              message={resourceErrorMessage(error)}
              onRetry={retry}
            />
          ) : (
            <div className="space-y-5">
              {refreshingWithData && (
                <p
                  role="status"
                  className="flex items-center gap-2 rounded-xl border border-border bg-surface px-3 py-2 text-xs text-muted"
                >
                  <Spinner className="h-3.5 w-3.5" />
                  Loading full details from the provider…
                </p>
              )}
              {activeQuery.isError && (
                <ErrorState
                  title={resourceErrorTitle(error, "Couldn't refresh full details")}
                  message={resourceErrorMessage(error)}
                  onRetry={retry}
                />
              )}

              {book && (
                <BookDetails
                  book={book}
                  savedId={saved?.resource_type === 'book' ? saved.id : undefined}
                />
              )}
              {video && (
                <VideoDetails
                  video={video}
                  savedId={saved?.resource_type === 'video' ? saved.id : undefined}
                />
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function BookDetails({ book, savedId }: { book: BookOut; savedId?: string }) {
  const authors = bookAuthorsLabel(book);
  const attribution = bookAttribution(book);
  const providerUrl = safeHttpUrl(book.provider_url);
  const subjects = book.subjects.map((subject) => subject.trim()).filter(Boolean);
  const metadata: { label: string; value: string }[] = [];
  if (book.publisher) metadata.push({ label: 'Publisher', value: book.publisher });
  if (book.published_date) metadata.push({ label: 'Published', value: book.published_date });
  if (book.language) metadata.push({ label: 'Language', value: book.language });
  if (book.isbn_10) metadata.push({ label: 'ISBN-10', value: book.isbn_10 });
  if (book.isbn_13) metadata.push({ label: 'ISBN-13', value: book.isbn_13 });

  return (
    <>
      <div className="flex flex-col gap-5 sm:flex-row">
        <div className="mx-auto h-56 w-40 shrink-0 overflow-hidden rounded-xl border border-border bg-surface sm:mx-0">
          <ResourceImage
            kind="book"
            src={book.cover_url}
            title={book.title}
            className="h-full w-full object-cover"
          />
        </div>

        <div className="min-w-0 flex-1 space-y-4">
          <p className="text-sm font-medium text-fg">
            {authors ?? 'Author not listed by the source'}
          </p>

          <dl className="grid gap-x-4 gap-y-2 text-sm sm:grid-cols-2">
            {metadata.map((item) => (
              <div key={item.label}>
                <dt className="text-xs font-medium uppercase tracking-wide text-muted">
                  {item.label}
                </dt>
                <dd className="mt-0.5 break-words text-fg">{item.value}</dd>
              </div>
            ))}
          </dl>

          {subjects.length > 0 && (
            <div>
              <p className="mb-1.5 text-xs font-medium uppercase tracking-wide text-muted">
                Subjects
              </p>
              <div className="flex flex-wrap gap-1.5">
                {subjects.map((subject) => (
                  <Badge key={subject} tone="neutral">
                    {subject}
                  </Badge>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      <div>
        <h3 className="text-sm font-semibold text-fg">Description</h3>
        {book.description ? (
          <p className="mt-1.5 whitespace-pre-line text-sm leading-relaxed text-muted">
            {book.description}
          </p>
        ) : (
          <p className="mt-1.5 text-sm text-muted">No description provided by the source.</p>
        )}
      </div>

      <div className="flex flex-col gap-3 border-t border-border pt-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
          {attribution && <span>Metadata source: {attribution}</span>}
          {providerUrl && (
            <a
              href={providerUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 font-medium text-primary hover:underline"
              aria-label={`Open ${book.title} in ${providerLabel(book.provider)}`}
            >
              Open in {providerLabel(book.provider)}
              <ExternalLink className="h-3 w-3" aria-hidden="true" />
            </a>
          )}
        </div>
        <ResourceSaveButton
          resourceType="book"
          provider={book.provider}
          providerId={book.provider_id}
          title={book.title}
          savedId={savedId}
          size="md"
        />
      </div>
    </>
  );
}

function VideoDetails({ video, savedId }: { video: VideoOut; savedId?: string }) {
  const duration = formatDuration(video.duration_seconds);
  const published = formatPublishedDate(video.published_at);
  const youtubeUrl =
    video.provider === 'youtube' && video.provider_id
      ? safeHttpUrl(video.video_url)
      : null;
  const attribution = video.attribution.trim() || null;
  const channel = video.channel_title?.trim() || 'Channel not listed by the source';

  return (
    <>
      <div className="overflow-hidden rounded-xl border border-border bg-surface">
        <div className="aspect-video w-full">
          <ResourceImage
            kind="video"
            src={video.thumbnail_url}
            title={video.title}
            className="h-full w-full object-cover"
          />
        </div>
      </div>

      <dl className="grid gap-x-4 gap-y-2 text-sm sm:grid-cols-3">
        <div>
          <dt className="text-xs font-medium uppercase tracking-wide text-muted">Channel</dt>
          <dd className="mt-0.5 break-words text-fg">{channel}</dd>
        </div>
        <div>
          <dt className="text-xs font-medium uppercase tracking-wide text-muted">Published</dt>
          <dd className="mt-0.5 text-fg">
            {published ?? 'Not listed by the source'}
          </dd>
        </div>
        <div>
          <dt className="text-xs font-medium uppercase tracking-wide text-muted">Duration</dt>
          <dd className="mt-0.5 tabular-nums text-fg">
            {duration ?? 'Not listed by the source'}
          </dd>
        </div>
      </dl>

      <div>
        <h3 className="text-sm font-semibold text-fg">Description</h3>
        {video.description ? (
          <p className="mt-1.5 whitespace-pre-line text-sm leading-relaxed text-muted">
            {video.description}
          </p>
        ) : (
          <p className="mt-1.5 text-sm text-muted">No description provided by the source.</p>
        )}
      </div>

      <div className="flex flex-col gap-3 border-t border-border pt-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
          {attribution && <span>Metadata source: {attribution}</span>}
          {youtubeUrl && (
            <a
              href={youtubeUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 font-medium text-primary hover:underline"
              aria-label={`Open ${video.title} on YouTube`}
            >
              Open on YouTube
              <ExternalLink className="h-3 w-3" aria-hidden="true" />
            </a>
          )}
        </div>
        <ResourceSaveButton
          resourceType="video"
          provider={video.provider}
          providerId={video.provider_id}
          title={video.title}
          savedId={savedId}
          size="md"
        />
      </div>
    </>
  );
}
