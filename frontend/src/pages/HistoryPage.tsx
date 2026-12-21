import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bookmark, History as HistoryIcon, Search } from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { Select } from '@/components/common/Select';
import { ResourceDetailsDialog, type ResourceDetailTarget } from '@/components/resources/ResourceDetailsDialog';
import { ResourcePagination } from '@/components/resources/ResourcePagination';
import { ResourceTabs } from '@/components/resources/ResourceTabs';
import { useResourceHistory, useSavedResources } from '@/hooks/useResources';
import type {
  HistoryAction,
  ResourceHistoryItem,
  ResourceType,
  SavedBook,
  SavedVideo,
} from '@/types/api';
import {
  HISTORY_ACTION_LABELS,
  HISTORY_ACTION_TONES,
  buildSavedIndex,
  formatDateTime,
  providerLabel,
  resourceErrorMessage,
  resourceErrorTitle,
  resourceTypeLabel,
  uniqueByKey,
} from '@/utils/resources';

type HistoryTabId = 'all' | ResourceType;

const HISTORY_TABS = [
  { id: 'all', label: 'All resources' },
  { id: 'book', label: 'Books' },
  { id: 'video', label: 'Videos' },
] as const;

const ACTION_FILTER_OPTIONS = [
  { value: '', label: 'All actions' },
  { value: 'searched', label: 'Searched' },
  { value: 'viewed', label: 'Viewed' },
  { value: 'saved', label: 'Saved' },
  { value: 'unsaved', label: 'Removed from saved' },
];

function historyKey(item: ResourceHistoryItem): string {
  return item.id;
}

function detailTargetFor(item: ResourceHistoryItem): ResourceDetailTarget | null {
  if (!item.provider_id) return null;
  if (item.resource_type === 'book') {
    if (item.provider !== 'google_books' && item.provider !== 'open_library') return null;
    return {
      kind: 'book',
      provider: item.provider,
      providerId: item.provider_id,
    };
  }
  if (item.provider !== 'youtube') return null;
  if (!/^[A-Za-z0-9_-]+$/.test(item.provider_id)) return null;
  return { kind: 'video', videoId: item.provider_id };
}

function HistoryListSkeleton() {
  return (
    <div role="status" aria-live="polite" aria-busy="true" className="space-y-3">
      <span className="sr-only">Loading resource history…</span>
      {Array.from({ length: 4 }, (_, index) => (
        <div
          key={index}
          aria-hidden="true"
          data-testid="history-skeleton"
          className="surface-card flex items-center gap-4 p-4 sm:p-5"
        >
          <div className="h-10 w-10 shrink-0 animate-pulse rounded-xl bg-surface" />
          <div className="min-w-0 flex-1 space-y-2">
            <div className="h-4 w-1/3 animate-pulse rounded bg-surface" />
            <div className="h-3 w-2/3 animate-pulse rounded bg-surface" />
            <div className="h-3 w-1/4 animate-pulse rounded bg-surface" />
          </div>
        </div>
      ))}
    </div>
  );
}

export function HistoryPage() {
  const [activeTab, setActiveTab] = useState<HistoryTabId>('all');
  const [actionFilter, setActionFilter] = useState<HistoryAction | ''>('');
  const [detailTarget, setDetailTarget] = useState<ResourceDetailTarget | null>(null);

  const resourceType = activeTab === 'all' ? undefined : activeTab;
  const action = actionFilter || undefined;

  const historyQuery = useResourceHistory(resourceType, action);
  const savedIndexQuery = useSavedResources(undefined, 50);
  const savedIndex = useMemo(
    () =>
      buildSavedIndex(
        savedIndexQuery.data?.pages.flatMap((page) => page.items) ?? [],
      ),
    [savedIndexQuery.data],
  );

  const items = useMemo(
    () =>
      uniqueByKey(
        historyQuery.data?.pages.flatMap((page) => page.items) ?? [],
        historyKey,
      ),
    [historyQuery.data],
  );
  const pages = historyQuery.data?.pages ?? [];
  const lastPage = pages[pages.length - 1];
  const total = lastPage?.total ?? 0;
  const hasFilters = activeTab !== 'all' || actionFilter !== '';

  const detailSaved = useMemo<SavedBook | SavedVideo | undefined>(() => {
    if (!detailTarget) return undefined;
    if (detailTarget.kind === 'book') {
      const entry = savedIndex.get(
        `book|${detailTarget.provider}|${detailTarget.providerId}`,
      );
      return entry?.resource_type === 'book' ? entry : undefined;
    }
    const entry = savedIndex.get(`video|youtube|${detailTarget.videoId}`);
    return entry?.resource_type === 'video' ? entry : undefined;
  }, [detailTarget, savedIndex]);

  const clearFilters = () => {
    setActiveTab('all');
    setActionFilter('');
  };

  return (
    <div className="space-y-6">
      <div className="flex items-start gap-3">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
          <HistoryIcon className="h-5 w-5" aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <h1 className="text-lg font-semibold tracking-tight text-fg">Resource History</h1>
          <p className="mt-0.5 text-sm leading-relaxed text-muted">
            Your real activity on books and videos: searches, detail views, saves, and
            removals. This history also helps explain your recommendations.
          </p>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm">
            <Link to="/books" className="font-medium text-primary hover:underline">
              Discover books
            </Link>
            <Link to="/videos" className="font-medium text-primary hover:underline">
              Learn through videos
            </Link>
            <Link to="/saved" className="font-medium text-primary hover:underline">
              View saved library
            </Link>
          </div>
        </div>
      </div>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <ResourceTabs
          idPrefix="history"
          label="Filter history by resource type"
          options={HISTORY_TABS}
          activeId={activeTab}
          onChange={(id) => setActiveTab(id as HistoryTabId)}
        />
        <div className="w-full sm:w-52">
          <Select
            label="Action"
            name="history-action"
            value={actionFilter}
            options={ACTION_FILTER_OPTIONS}
            onChange={(event) => setActionFilter(event.target.value as HistoryAction | '')}
          />
        </div>
      </div>

      <div
        id={`history-panel-${activeTab}`}
        role="tabpanel"
        aria-labelledby={`history-tab-${activeTab}`}
        className="space-y-4"
      >
        {historyQuery.isLoading ? (
          <HistoryListSkeleton />
        ) : historyQuery.isError && items.length === 0 ? (
          <ErrorState
            title={resourceErrorTitle(historyQuery.error, "We couldn't load your resource history")}
            message={resourceErrorMessage(historyQuery.error)}
            onRetry={() => void historyQuery.refetch()}
          />
        ) : items.length === 0 ? (
          <EmptyState
            icon={hasFilters ? Search : Bookmark}
            title={hasFilters ? 'No matching activity' : 'No resource history yet'}
            description={
              hasFilters
                ? 'No searches, views, saves, or removals match the selected filters.'
                : 'Search for books or videos, open their details, or save them and your activity will appear here.'
            }
            action={
              hasFilters ? (
                <Button type="button" variant="secondary" size="sm" onClick={clearFilters}>
                  Clear filters
                </Button>
              ) : (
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
              )
            }
          />
        ) : (
          <>
            {historyQuery.isError && (
              <ErrorState
                title="Couldn't refresh your resource history"
                message={resourceErrorMessage(historyQuery.error)}
                onRetry={() => void historyQuery.refetch()}
              />
            )}

            <ul className="space-y-3" aria-label="Resource history entries">
              {items.map((item) => {
                const target = detailTargetFor(item);
                const timestamp = formatDateTime(item.created_at);

                return (
                  <li key={item.id} className="surface-card p-4 sm:p-5">
                    <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge tone={HISTORY_ACTION_TONES[item.action]}>
                            {HISTORY_ACTION_LABELS[item.action] ?? item.action}
                          </Badge>
                          <Badge tone="neutral">{resourceTypeLabel(item.resource_type)}</Badge>
                          <span className="text-xs text-muted">
                            {providerLabel(item.provider)}
                          </span>
                        </div>

                        {item.query ? (
                          <p className="mt-2 break-words text-sm text-fg">
                            <span className="text-muted">Query: </span>
                            <span className="font-medium">“{item.query}”</span>
                          </p>
                        ) : (
                          <p className="mt-2 text-sm text-fg">
                            {item.action === 'saved'
                              ? `Saved ${item.resource_type} to your library`
                              : item.action === 'unsaved'
                                ? `Removed ${item.resource_type} from your saved library`
                                : item.action === 'viewed'
                                  ? `Viewed ${item.resource_type} details`
                                  : 'Resource activity'}
                          </p>
                        )}

                        {item.provider_id && (
                          <p className="mt-1 break-all text-xs text-muted">
                            Resource ID: {item.provider_id}
                          </p>
                        )}
                        {timestamp && (
                          <p className="mt-1 text-xs text-muted">
                            <time dateTime={item.created_at}>{timestamp}</time>
                          </p>
                        )}
                      </div>

                      <div className="flex shrink-0 flex-wrap items-center gap-2">
                        {item.query && item.resource_type === 'book' && (
                          <Link
                            to="/books"
                            className="inline-flex items-center rounded-lg border border-border bg-card px-3 py-1.5 text-xs font-medium text-fg transition-colors hover:bg-surface"
                          >
                            Search books
                          </Link>
                        )}
                        {item.query && item.resource_type === 'video' && (
                          <Link
                            to="/videos"
                            className="inline-flex items-center rounded-lg border border-border bg-card px-3 py-1.5 text-xs font-medium text-fg transition-colors hover:bg-surface"
                          >
                            Search videos
                          </Link>
                        )}
                        {target && (
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            onClick={() => setDetailTarget(target)}
                            aria-label={`View details for ${providerLabel(item.provider)} resource ${item.provider_id ?? ''}`}
                          >
                            Details
                          </Button>
                        )}
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>

            <ResourcePagination
              itemCount={items.length}
              total={total}
              itemNoun="history entry"
              hasNextPage={Boolean(historyQuery.hasNextPage)}
              isFetchingNextPage={historyQuery.isFetchingNextPage}
              isFetchNextPageError={Boolean(historyQuery.isFetchNextPageError)}
              error={historyQuery.error}
              loadingLabel="Loading more history…"
              endLabel="You've reached the end of your resource history."
              onLoadMore={() => {
                if (historyQuery.hasNextPage && !historyQuery.isFetchingNextPage) {
                  void historyQuery.fetchNextPage();
                }
              }}
            />
          </>
        )}
      </div>

      {detailTarget && (
        <ResourceDetailsDialog
          key={
            detailTarget.kind === 'book'
              ? `book:${detailTarget.provider}:${detailTarget.providerId}`
              : `video:${detailTarget.videoId}`
          }
          target={detailTarget}
          saved={detailSaved}
          onClose={() => setDetailTarget(null)}
        />
      )}
    </div>
  );
}
