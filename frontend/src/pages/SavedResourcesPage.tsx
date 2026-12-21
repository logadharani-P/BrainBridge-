import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { BookOpen, Bookmark, PlayCircle } from 'lucide-react';

import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { ResourceDetailsDialog } from '@/components/resources/ResourceDetailsDialog';
import { ResourceGridSkeleton } from '@/components/resources/ResourceCardSkeleton';
import { ResourcePagination } from '@/components/resources/ResourcePagination';
import { ResourceTabs } from '@/components/resources/ResourceTabs';
import { SavedResourceGrid } from '@/components/resources/SavedResourceGrid';
import { useSavedResources } from '@/hooks/useResources';
import type {
  BookOut,
  ResourceType,
  SavedResource,
  SavedResourceListResponse,
  VideoOut,
} from '@/types/api';
import {
  buildSavedIndex,
  resourceErrorMessage,
  resourceErrorTitle,
  uniqueByKey,
} from '@/utils/resources';

type SavedTabId = 'all' | ResourceType;

const SAVED_TABS = [
  { id: 'all', label: 'All saved' },
  { id: 'book', label: 'Books' },
  { id: 'video', label: 'Videos' },
] as const;

function savedKey(item: SavedResource): string {
  return item.id;
}

export function SavedResourcesPage() {
  const [activeTab, setActiveTab] = useState<SavedTabId>('all');
  const [openBook, setOpenBook] = useState<BookOut | null>(null);
  const [openVideo, setOpenVideo] = useState<VideoOut | null>(null);

  const resourceType = activeTab === 'all' ? undefined : activeTab;
  const savedQuery = useSavedResources(resourceType, 20);

  const items = useMemo(
    () =>
      uniqueByKey(
        savedQuery.data?.pages.flatMap((page: SavedResourceListResponse) => page.items) ?? [],
        savedKey,
      ),
    [savedQuery.data],
  );

  const savedIndex = useMemo(() => buildSavedIndex(items), [items]);
  const pages = savedQuery.data?.pages ?? [];
  const lastPage = pages[pages.length - 1];
  const total = lastPage?.total ?? 0;

  const savedBook = openBook
    ? (() => {
        const entry = savedIndex.get(`book|${openBook.provider}|${openBook.provider_id}`);
        return entry?.resource_type === 'book' ? entry : undefined;
      })()
    : undefined;
  const savedVideo = openVideo
    ? (() => {
        const entry = savedIndex.get(`video|${openVideo.provider}|${openVideo.provider_id}`);
        return entry?.resource_type === 'video' ? entry : undefined;
      })()
    : undefined;

  return (
    <div className="space-y-6">
      <div className="flex items-start gap-3">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
          <Bookmark className="h-5 w-5" aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <h1 className="text-lg font-semibold tracking-tight text-fg">Saved Library</h1>
          <p className="mt-0.5 text-sm leading-relaxed text-muted">
            Books and videos you have saved to your BrainBridge account.
          </p>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm">
            <Link to="/books" className="font-medium text-primary hover:underline">
              Discover books
            </Link>
            <Link to="/videos" className="font-medium text-primary hover:underline">
              Learn through videos
            </Link>
            <Link to="/history" className="font-medium text-primary hover:underline">
              View resource history
            </Link>
          </div>
        </div>
      </div>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <ResourceTabs
          idPrefix="saved"
          label="Filter saved resources"
          options={SAVED_TABS}
          activeId={activeTab}
          onChange={(id) => setActiveTab(id as SavedTabId)}
        />
        {!savedQuery.isLoading && !savedQuery.isError && items.length > 0 && (
          <p className="text-xs text-muted" aria-live="polite">
            {total} saved {total === 1 ? 'resource' : 'resources'} in this view
          </p>
        )}
      </div>

      <div
        id={`saved-panel-${activeTab}`}
        role="tabpanel"
        aria-labelledby={`saved-tab-${activeTab}`}
        className="space-y-4"
      >
        {savedQuery.isLoading ? (
          <ResourceGridSkeleton kind={activeTab === 'video' ? 'video' : 'book'} />
        ) : savedQuery.isError && items.length === 0 ? (
          <ErrorState
            title={resourceErrorTitle(savedQuery.error, "We couldn't load your saved library")}
            message={resourceErrorMessage(savedQuery.error)}
            onRetry={() => void savedQuery.refetch()}
          />
        ) : items.length === 0 ? (
          activeTab === 'book' ? (
            <EmptyState
              icon={BookOpen}
              title="No saved books yet"
              description="Search for books and choose Save to keep them here for later."
              action={
                <Link
                  to="/books"
                  className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-card px-3.5 py-2 text-sm font-medium text-fg transition-colors hover:bg-surface"
                >
                  Discover books
                </Link>
              }
            />
          ) : activeTab === 'video' ? (
            <EmptyState
              icon={PlayCircle}
              title="No saved videos yet"
              description="Search for videos and choose Save to keep them here for later."
              action={
                <Link
                  to="/videos"
                  className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-card px-3.5 py-2 text-sm font-medium text-fg transition-colors hover:bg-surface"
                >
                  Learn through videos
                </Link>
              }
            />
          ) : (
            <EmptyState
              icon={Bookmark}
              title="Nothing saved yet"
              description="Save books and videos from their search results or detail views to build your personal library."
              action={
                <div className="flex flex-wrap justify-center gap-2">
                  <Link
                    to="/books"
                    className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-card px-3.5 py-2 text-sm font-medium text-fg transition-colors hover:bg-surface"
                  >
                    Discover books
                  </Link>
                  <Link
                    to="/videos"
                    className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-card px-3.5 py-2 text-sm font-medium text-fg transition-colors hover:bg-surface"
                  >
                    Learn through videos
                  </Link>
                </div>
              }
            />
          )
        ) : (
          <>
            {savedQuery.isError && (
              <ErrorState
                title="Couldn't refresh your saved library"
                message={resourceErrorMessage(savedQuery.error)}
                onRetry={() => void savedQuery.refetch()}
              />
            )}
            <SavedResourceGrid
              items={items}
              onOpenBook={setOpenBook}
              onOpenVideo={setOpenVideo}
            />

            <ResourcePagination
              itemCount={items.length}
              total={total}
              itemNoun="saved resource"
              hasNextPage={Boolean(savedQuery.hasNextPage)}
              isFetchingNextPage={savedQuery.isFetchingNextPage}
              isFetchNextPageError={Boolean(savedQuery.isFetchNextPageError)}
              error={savedQuery.error}
              loadingLabel="Loading more saved resources…"
              endLabel="You've reached the end of your saved resources."
              onLoadMore={() => {
                if (savedQuery.hasNextPage && !savedQuery.isFetchingNextPage) {
                  void savedQuery.fetchNextPage();
                }
              }}
            />
          </>
        )}
      </div>

      {openBook && (
        <ResourceDetailsDialog
          key={`book:${openBook.provider}:${openBook.provider_id}`}
          target={{
            kind: 'book',
            provider: openBook.provider,
            providerId: openBook.provider_id,
            initial: openBook,
          }}
          saved={savedBook}
          onClose={() => setOpenBook(null)}
        />
      )}
      {openVideo && (
        <ResourceDetailsDialog
          key={`video:${openVideo.provider}:${openVideo.provider_id}`}
          target={{
            kind: 'video',
            videoId: openVideo.provider_id,
            initial: openVideo,
          }}
          saved={savedVideo}
          onClose={() => setOpenVideo(null)}
        />
      )}
    </div>
  );
}
