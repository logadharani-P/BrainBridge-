import { Button } from '@/components/common/Button';
import { ErrorState } from '@/components/common/ErrorState';
import { resourceErrorMessage } from '@/utils/resources';

interface ResourcePaginationProps {
  itemCount: number;
  total?: number | null;
  itemNoun: string;
  hasNextPage: boolean;
  isFetchingNextPage: boolean;
  isFetchNextPageError?: boolean;
  error?: unknown;
  onLoadMore: () => void;
  loadingLabel?: string;
  endLabel?: string;
}

function pluralize(noun: string, count: number): string {
  if (count === 1) return noun;
  if (noun.endsWith('y')) return `${noun.slice(0, -1)}ies`;
  return `${noun}s`;
}

/**
 * Consistent paging footer: count, load-more button, retry for a failed next
 * page and a clear end-of-results state so no spinner can run forever.
 */
export function ResourcePagination({
  itemCount,
  total,
  itemNoun,
  hasNextPage,
  isFetchingNextPage,
  isFetchNextPageError = false,
  error,
  onLoadMore,
  loadingLabel = 'Loading more…',
  endLabel = "You've reached the end of the results.",
}: ResourcePaginationProps) {
  if (itemCount === 0) return null;

  const summary =
    typeof total === 'number'
      ? `Showing ${itemCount} of ${total} ${pluralize(itemNoun, total)}`
      : `Showing ${itemCount} ${pluralize(itemNoun, itemCount)}`;

  return (
    <div className="space-y-3 pt-1">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-xs text-muted" aria-live="polite">
          {summary}
        </p>
        {hasNextPage ? (
          <Button
            type="button"
            variant="secondary"
            size="sm"
            loading={isFetchingNextPage}
            disabled={isFetchingNextPage}
            onClick={onLoadMore}
          >
            {isFetchingNextPage ? loadingLabel : 'Load more'}
          </Button>
        ) : (
          <p role="status" className="text-xs text-muted">
            {endLabel}
          </p>
        )}
      </div>

      {isFetchNextPageError && (
        <ErrorState
          title="Couldn't load more results"
          message={resourceErrorMessage(error, 'Please try loading the next page again.')}
          onRetry={onLoadMore}
          retryLabel="Retry page"
        />
      )}
    </div>
  );
}
