import { useId } from 'react';
import { Link } from 'react-router-dom';
import { Sparkles } from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { BookCard } from '@/components/resources/BookCard';
import { ResourceGridSkeleton } from '@/components/resources/ResourceCardSkeleton';
import { VideoCard } from '@/components/resources/VideoCard';
import { useRecommendations } from '@/hooks/useResources';
import type {
  BookOut,
  BookProvider,
  SavedResource,
  VideoOut,
} from '@/types/api';
import {
  bookProviderLabel,
  formatBasisLabel,
  resourceErrorMessage,
  savedForBook,
  savedForVideo,
} from '@/utils/resources';

interface RecommendationsPanelProps {
  mediaType: 'books' | 'videos';
  bookProvider?: BookProvider;
  savedIndex: Map<string, SavedResource>;
  onOpenBook: (book: BookOut) => void;
  onOpenVideo: (video: VideoOut) => void;
}

export function RecommendationsPanel({
  mediaType,
  bookProvider,
  savedIndex,
  onOpenBook,
  onOpenVideo,
}: RecommendationsPanelProps) {
  const headingId = useId();
  const query = useRecommendations(mediaType, bookProvider);
  const data = query.data;
  const books = data?.books ?? [];
  const videos = data?.videos ?? [];
  const hasItems = mediaType === 'books' ? books.length > 0 : videos.length > 0;

  return (
    <section aria-labelledby={headingId} className="space-y-4">
      <div>
        <h2 id={headingId} className="flex items-center gap-2 text-lg font-semibold tracking-tight text-fg">
          <Sparkles className="h-5 w-5 text-primary" aria-hidden="true" />
          Recommended {mediaType === 'books' ? 'books' : 'videos'} for you
        </h2>
        <p className="mt-1 text-sm text-muted">
          Ranked from your profile and real BrainBridge activity — saves, searches and views.
          Every suggestion explains which signals matched.
        </p>
      </div>

      {query.isLoading ? (
        <ResourceGridSkeleton kind={mediaType === 'books' ? 'book' : 'video'} />
      ) : query.isError ? (
        <ErrorState
          title="We couldn't load recommendations"
          message={resourceErrorMessage(query.error)}
          onRetry={() => void query.refetch()}
        />
      ) : data ? (
        <>
          {(data.basis.length > 0 || data.activity.length > 0) && (
            <div className="flex flex-col gap-2.5 rounded-xl border border-border bg-card p-3.5">
              {data.fallback_from && (
                <p className="text-xs text-muted" role="status">
                  {bookProviderLabel(data.fallback_from)} was unavailable, so
                  recommendations come from Open Library.
                </p>
              )}
              {data.basis.length > 0 && (
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-medium text-muted">Based on:</span>
                  <ul className="flex flex-wrap gap-1.5" aria-label="Signals used for recommendations">
                    {data.basis.map((basis) => (
                      <li key={basis}>
                        <Badge tone="primary">{formatBasisLabel(basis)}</Badge>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {data.activity.length > 0 && (
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-medium text-muted">Recent activity considered:</span>
                  <ul className="flex flex-wrap gap-1.5" aria-label="Recent activity used for recommendations">
                    {data.activity.map((activity, index) => (
                      <li
                        key={`${activity.kind}:${activity.resource_type ?? 'all'}:${
                          activity.provider_id ?? activity.label
                        }:${index}`}
                      >
                        <Badge tone="neutral">{activity.label}</Badge>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          {!hasItems ? (
            <EmptyState
              icon={Sparkles}
              title="No personalized recommendations yet"
              description={
                data.message ??
                'Add learning interests or a programme to your profile to get recommendations.'
              }
              action={
                <Link
                  to="/profile"
                  className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-card px-3.5 py-2 text-sm font-medium text-fg transition-colors hover:bg-surface"
                >
                  Update your profile
                </Link>
              }
            />
          ) : mediaType === 'books' ? (
            <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {books.map((book) => (
                <BookCard
                  key={`${book.provider}:${book.provider_id}`}
                  book={book}
                  saved={savedForBook(savedIndex, book)}
                  onOpen={onOpenBook}
                  recommendationReason={book.reason}
                  previouslyViewed={book.previously_viewed}
                />
              ))}
            </ul>
          ) : (
            <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {videos.map((video) => (
                <VideoCard
                  key={`${video.provider}:${video.provider_id}`}
                  video={video}
                  saved={savedForVideo(savedIndex, video)}
                  onOpen={onOpenVideo}
                  recommendationReason={video.reason}
                  previouslyViewed={video.previously_viewed}
                />
              ))}
            </ul>
          )}
        </>
      ) : null}
    </section>
  );
}
