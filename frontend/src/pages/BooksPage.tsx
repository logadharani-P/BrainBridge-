import { useMemo, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { BookOpenText, Library, Search, SearchX } from 'lucide-react';

import { Button } from '@/components/common/Button';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { Input } from '@/components/common/Input';
import { Select } from '@/components/common/Select';
import { BookCard } from '@/components/resources/BookCard';
import { RecommendationsPanel } from '@/components/resources/RecommendationsPanel';
import { ResourceDetailsDialog } from '@/components/resources/ResourceDetailsDialog';
import { ResourceGridSkeleton } from '@/components/resources/ResourceCardSkeleton';
import { ResourcePagination } from '@/components/resources/ResourcePagination';
import {
  useBookSearch,
  useDebouncedValue,
  useSavedResources,
} from '@/hooks/useResources';
import type { BookOut, BookProvider } from '@/types/api';
import {
  BOOK_PROVIDER_OPTIONS,
  bookProviderLabel,
  buildSavedIndex,
  resourceErrorMessage,
  resourceErrorTitle,
  savedForBook,
  uniqueByKey,
} from '@/utils/resources';

function bookKey(book: BookOut): string {
  return `${book.provider}:${book.provider_id}`;
}

export function BooksPage() {
  const [draft, setDraft] = useState('');
  const [provider, setProvider] = useState<BookProvider>('google_books');
  const [submittedQuery, setSubmittedQuery] = useState('');
  const [openBook, setOpenBook] = useState<BookOut | null>(null);

  const trimmedDraft = draft.trim();
  const debouncedDraft = useDebouncedValue(trimmedDraft, 450);
  const autoQuery =
    trimmedDraft.length >= 2 && debouncedDraft === trimmedDraft ? trimmedDraft : '';
  const activeQuery = submittedQuery || autoQuery;
  const hasQuery = activeQuery.trim().length > 0;

  const searchQuery = useBookSearch(activeQuery, provider);
  const savedIndexQuery = useSavedResources(undefined, 50);
  const savedIndex = useMemo(
    () =>
      buildSavedIndex(
        savedIndexQuery.data?.pages.flatMap((page) => page.items) ?? [],
      ),
    [savedIndexQuery.data],
  );

  const items = useMemo(
    () => uniqueByKey(searchQuery.data?.pages.flatMap((page) => page.items) ?? [], bookKey),
    [searchQuery.data],
  );
  const pages = searchQuery.data?.pages ?? [];
  const lastPage = pages[pages.length - 1];
  const total = lastPage?.total ?? null;
  const providerName = pages[0]?.provider_name ?? bookProviderLabel(provider);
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
    // Any edit starts a fresh debounced query instead of reusing the previous submit.
    setSubmittedQuery('');
  };

  const displayedFilters = hasQuery && activeQuery ? activeQuery : null;

  return (
    <div className="space-y-6">
      <div className="flex items-start gap-3">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
          <Library className="h-5 w-5" aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <h1 className="text-lg font-semibold tracking-tight text-fg">Discover Books</h1>
          <p className="mt-0.5 text-sm leading-relaxed text-muted">
            Search real book metadata from Google Books and Open Library, view details,
            and save books to your personal library.
          </p>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm">
            <Link
              to="/saved"
              className="font-medium text-primary hover:underline"
            >
              View saved books &amp; videos
            </Link>
            <Link
              to="/history"
              className="font-medium text-primary hover:underline"
            >
              View resource history
            </Link>
          </div>
        </div>
      </div>

      <section aria-label="Book search" className="surface-card p-4 sm:p-5">
        <form onSubmit={submitSearch} className="flex flex-col gap-3 lg:flex-row lg:items-start">
          <div className="min-w-0 flex-1">
            <Input
              label="Search books"
              name="book-query"
              type="search"
              value={draft}
              onChange={(event) => handleDraftChange(event.target.value)}
              placeholder="Title, author, subject, or keyword"
              maxLength={200}
              autoComplete="off"
              hint="Results appear as you type after a short pause, or press Search."
            />
          </div>
          <div className="w-full lg:w-48">
            <Select
              label="Book source"
              name="book-provider"
              value={provider}
              options={BOOK_PROVIDER_OPTIONS}
              onChange={(event) => setProvider(event.target.value as BookProvider)}
            />
          </div>
          <div className="lg:pt-[26px]">
            <Button
              type="submit"
              loading={Boolean(hasQuery && searchQuery.isLoading && searchQuery.isFetching)}
              disabled={!draft.trim()}
              className="w-full lg:w-auto"
              leftIcon={<Search className="h-4 w-4" aria-hidden="true" />}
            >
              Search
            </Button>
          </div>
        </form>
      </section>

      {!displayedFilters ? (
        <>
          <section aria-labelledby="book-search-start-heading" className="space-y-3">
            <h2 id="book-search-start-heading" className="sr-only">
              Start searching for books
            </h2>
            <EmptyState
              icon={BookOpenText}
              title="Find your next study read"
              description="Enter a title, author, subject, or keyword above to search real book metadata. You can save any result to revisit it later."
            />
          </section>

          <RecommendationsPanel
            mediaType="books"
            bookProvider={provider}
            savedIndex={savedIndex}
            onOpenBook={setOpenBook}
            onOpenVideo={() => undefined}
          />
        </>
      ) : (
        <section aria-labelledby="book-results-heading" className="space-y-4">
          <div className="flex flex-col gap-1">
            <h2
              id="book-results-heading"
              className="text-base font-semibold tracking-tight text-fg"
            >
              Search results for “{displayedFilters}”
            </h2>
            <p className="text-xs text-muted">
              Source: {providerName}
              {attribution ? ` · ${attribution}` : ''}
            </p>
            {lastPage?.fallback_from && (
              <p className="text-xs text-muted" role="status">
                {bookProviderLabel(lastPage.fallback_from)} was unavailable, so these
                results come from {providerName}.
              </p>
            )}
          </div>

          {searchQuery.isLoading ? (
            <ResourceGridSkeleton kind="book" />
          ) : searchQuery.isError && items.length === 0 ? (
            <ErrorState
              title={resourceErrorTitle(
                searchQuery.error,
                "We couldn't search books right now",
              )}
              message={resourceErrorMessage(searchQuery.error)}
              onRetry={() => void searchQuery.refetch()}
            />
          ) : items.length === 0 ? (
            <EmptyState
              icon={SearchX}
              title={`No books found for “${displayedFilters}”`}
              description="Check the spelling or try a broader title, author, or subject. You can also switch the book source."
            />
          ) : (
            <>
              <ul
                className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3"
                aria-label="Book search results"
              >
                {items.map((book) => (
                  <BookCard
                    key={bookKey(book)}
                    book={book}
                    saved={savedForBook(savedIndex, book)}
                    onOpen={setOpenBook}
                  />
                ))}
              </ul>
              <ResourcePagination
                itemCount={items.length}
                total={total}
                itemNoun="book"
                hasNextPage={Boolean(searchQuery.hasNextPage)}
                isFetchingNextPage={searchQuery.isFetchingNextPage}
                isFetchNextPageError={Boolean(searchQuery.isFetchNextPageError)}
                error={searchQuery.error}
                loadingLabel="Loading more books…"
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

      {openBook && (
        <ResourceDetailsDialog
          key={`book:${openBook.provider}:${openBook.provider_id}`}
          target={{
            kind: 'book',
            provider: openBook.provider,
            providerId: openBook.provider_id,
            initial: openBook,
          }}
          saved={savedForBook(savedIndex, openBook)}
          onClose={() => setOpenBook(null)}
        />
      )}
    </div>
  );
}
