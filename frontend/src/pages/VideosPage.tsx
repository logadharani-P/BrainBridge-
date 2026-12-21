import { useMemo, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { PlayCircle, Search, SearchX } from 'lucide-react';

import { Button } from '@/components/common/Button';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { Input } from '@/components/common/Input';
import { RecommendationsPanel } from '@/components/resources/RecommendationsPanel';
import { ResourceDetailsDialog } from '@/components/resources/ResourceDetailsDialog';
import { ResourceGridSkeleton } from '@/components/resources/ResourceCardSkeleton';
import { ResourcePagination } from '@/components/resources/ResourcePagination';
import { VideoCard } from '@/components/resources/VideoCard';
import {
  useDebouncedValue,
  useSavedResources,
  useVideoSearch,
} from '@/hooks/useResources';
import type { VideoOut } from '@/types/api';
import {
  buildSavedIndex,
  resourceErrorMessage,
  resourceErrorTitle,
  savedForVideo,
  uniqueByKey,
} from '@/utils/resources';

function videoKey(video: VideoOut): string {
  return `${video.provider}:${video.provider_id}`;
}

export function VideosPage() {
  const [draft, setDraft] = useState('');
  const [submittedQuery, setSubmittedQuery] = useState('');
  const [openVideo, setOpenVideo] = useState<VideoOut | null>(null);

  const trimmedDraft = draft.trim();
  const debouncedDraft = useDebouncedValue(trimmedDraft, 450);
  const autoQuery =
    trimmedDraft.length >= 2 && debouncedDraft === trimmedDraft ? trimmedDraft : '';
  const activeQuery = submittedQuery || autoQuery;
  const hasQuery = activeQuery.trim().length > 0;

  const searchQuery = useVideoSearch(activeQuery);
  const savedIndexQuery = useSavedResources(undefined, 50);
  const savedIndex = useMemo(
    () =>
      buildSavedIndex(
        savedIndexQuery.data?.pages.flatMap((page) => page.items) ?? [],
      ),
    [savedIndexQuery.data],
  );

  const items = useMemo(
    () => uniqueByKey(searchQuery.data?.pages.flatMap((page) => page.items) ?? [], videoKey),
    [searchQuery.data],
  );
  const pages = searchQuery.data?.pages ?? [];
  const lastPage = pages[pages.length - 1];
  const total = lastPage?.total ?? null;
  const providerName = pages[0]?.provider_name ?? 'YouTube';
  const rawAttribution = pages[0]?.attribution?.trim() || null;
  const attribution =
    rawAttribution && rawAttribution.toLowerCase() !== providerName.toLowerCase()
      ? rawAttribution
      : null;

  const submitSearch = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const cleaned = draft.trim();
    if (!cleaned) {
      setSubmittedQuery('');
      return;
    }
    setSubmittedQuery(cleaned);
  };

  const handleDraftChange = (value: string) => {
    setDraft(value);
    setSubmittedQuery('');
  };

  return (
    <div className="space-y-6">
      <div className="flex items-start gap-3">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
          <PlayCircle className="h-5 w-5" aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <h1 className="text-lg font-semibold tracking-tight text-fg">Learn Through Videos</h1>
          <p className="mt-0.5 text-sm leading-relaxed text-muted">
            Find educational videos through the official YouTube Data API v3, read real
            metadata, and save videos to revisit later.
          </p>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm">
            <Link to="/saved" className="font-medium text-primary hover:underline">
              View saved books &amp; videos
            </Link>
            <Link to="/history" className="font-medium text-primary hover:underline">
              View resource history
            </Link>
          </div>
        </div>
      </div>

      <section aria-label="Video search" className="surface-card p-4 sm:p-5">
        <form onSubmit={submitSearch} className="flex flex-col gap-3 sm:flex-row sm:items-start">
          <div className="min-w-0 flex-1">
            <Input
              label="Search videos"
              name="video-query"
              type="search"
              value={draft}
              onChange={(event) => handleDraftChange(event.target.value)}
              placeholder="Topic, concept, or keyword"
              maxLength={200}
              autoComplete="off"
              hint="Results appear as you type after a short pause, or press Search."
            />
          </div>
          <div className="sm:pt-[26px]">
            <Button
              type="submit"
              loading={Boolean(hasQuery && searchQuery.isFetching && items.length === 0)}
              disabled={!draft.trim()}
              className="w-full sm:w-auto"
              leftIcon={<Search className="h-4 w-4" aria-hidden="true" />}
            >
              Search
            </Button>
          </div>
        </form>
      </section>

      {!hasQuery ? (
        <>
          <section aria-labelledby="video-search-start-heading" className="space-y-3">
            <h2 id="video-search-start-heading" className="sr-only">
              Start searching for videos
            </h2>
            <EmptyState
              icon={PlayCircle}
              title="Find a video to learn from"
              description="Search a topic or keyword above to see real videos from YouTube. Save any result to revisit it later."
            />
          </section>

          <RecommendationsPanel
            mediaType="videos"
            savedIndex={savedIndex}
            onOpenBook={() => undefined}
            onOpenVideo={setOpenVideo}
          />
        </>
      ) : (
        <section aria-labelledby="video-results-heading" className="space-y-4">
          <div className="flex flex-col gap-1">
            <h2
              id="video-results-heading"
              className="text-base font-semibold tracking-tight text-fg"
            >
              Search results for “{activeQuery}”
            </h2>
            <p className="text-xs text-muted">
              Source: {providerName}
              {attribution ? ` · ${attribution}` : ''}
            </p>
          </div>

          {searchQuery.isLoading ? (
            <ResourceGridSkeleton kind="video" />
          ) : searchQuery.isError && items.length === 0 ? (
            <ErrorState
              title={resourceErrorTitle(
                searchQuery.error,
                "We couldn't search videos right now",
              )}
              message={resourceErrorMessage(searchQuery.error)}
              onRetry={() => void searchQuery.refetch()}
            />
          ) : items.length === 0 ? (
            <EmptyState
              icon={SearchX}
              title={`No videos found for “${activeQuery}”`}
              description="Try a different topic or a broader keyword."
            />
          ) : (
            <>
              <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3" aria-label="Video search results">
                {items.map((video) => (
                  <VideoCard
                    key={videoKey(video)}
                    video={video}
                    saved={savedForVideo(savedIndex, video)}
                    onOpen={setOpenVideo}
                  />
                ))}
              </ul>
              <ResourcePagination
                itemCount={items.length}
                total={total}
                itemNoun="video"
                hasNextPage={Boolean(searchQuery.hasNextPage)}
                isFetchingNextPage={searchQuery.isFetchingNextPage}
                isFetchNextPageError={Boolean(searchQuery.isFetchNextPageError)}
                error={searchQuery.error}
                loadingLabel="Loading more videos…"
                onLoadMore={() => {
                  if (searchQuery.hasNextPage && !searchQuery.isFetchingNextPage) {
                    void searchQuery.fetchNextPage();
                  }
                }}
              />
            </>
          )}
        </section>
      )}

      {openVideo && (
        <ResourceDetailsDialog
          key={`video:${openVideo.provider}:${openVideo.provider_id}`}
          target={{
            kind: 'video',
            videoId: openVideo.provider_id,
            initial: openVideo,
          }}
          saved={savedForVideo(savedIndex, openVideo)}
          onClose={() => setOpenVideo(null)}
        />
      )}
    </div>
  );
}
