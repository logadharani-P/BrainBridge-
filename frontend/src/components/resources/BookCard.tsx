import { ExternalLink, Sparkles } from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { ResourceImage } from '@/components/resources/ResourceImage';
import { ResourceSaveButton } from '@/components/resources/ResourceSaveButton';
import type { BookOut, SavedBook } from '@/types/api';
import {
  bookAttribution,
  bookAuthorsLabel,
  providerLabel,
  safeHttpUrl,
} from '@/utils/resources';

interface BookCardProps {
  book: BookOut;
  saved?: SavedBook;
  onOpen: (book: BookOut) => void;
  recommendationReason?: string;
  previouslyViewed?: boolean;
}

export function BookCard({
  book,
  saved,
  onOpen,
  recommendationReason,
  previouslyViewed = false,
}: BookCardProps) {
  const authors = bookAuthorsLabel(book);
  const attribution = bookAttribution(book);
  const providerUrl = safeHttpUrl(book.provider_url);
  const publication = [book.publisher, book.published_date]
    .map((value) => value?.trim())
    .filter((value): value is string => Boolean(value))
    .join(' · ');
  const subjects = book.subjects.map((subject) => subject.trim()).filter(Boolean);

  return (
    <li className="h-full">
      <article className="surface-card flex h-full flex-col overflow-hidden">
        <div className="flex gap-4 p-4 sm:p-5">
          <div className="h-32 w-24 shrink-0 overflow-hidden rounded-xl border border-border bg-surface sm:h-40 sm:w-28">
            <ResourceImage
              kind="book"
              src={book.cover_url}
              title={book.title}
              className="h-full w-full object-cover"
            />
          </div>

          <div className="min-w-0 flex-1">
            <h3 className="text-sm font-semibold leading-snug text-fg sm:text-base">
              <button
                type="button"
                onClick={() => onOpen(book)}
                className="break-words text-left transition-colors hover:text-primary hover:underline"
                aria-label={`View book details: ${book.title}`}
              >
                {book.title}
              </button>
            </h3>
            <p className="mt-1 text-xs text-muted sm:text-sm">
              {authors ?? 'Author not listed by the source'}
            </p>
            {publication && <p className="mt-1 text-xs text-muted">{publication}</p>}
            {subjects.length > 0 && (
              <div className="mt-2.5 flex flex-wrap gap-1.5">
                {subjects.slice(0, 3).map((subject) => (
                  <Badge key={subject} tone="neutral">
                    {subject}
                  </Badge>
                ))}
                {subjects.length > 3 && (
                  <span className="self-center text-[11px] text-muted">
                    +{subjects.length - 3} more
                  </span>
                )}
              </div>
            )}
          </div>
        </div>

        {book.description && (
          <p className="line-clamp-3 px-4 text-sm leading-relaxed text-muted sm:px-5">
            {book.description}
          </p>
        )}

        {recommendationReason && (
          <div className="mx-4 mt-3 rounded-xl border border-primary/20 bg-primary/5 p-3 sm:mx-5">
            <p className="flex items-center gap-1.5 text-xs font-semibold text-primary">
              <Sparkles className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              Why this is recommended
            </p>
            <p className="mt-1 text-xs leading-relaxed text-fg">{recommendationReason}</p>
            {previouslyViewed && (
              <p className="mt-1.5 text-[11px] font-medium text-muted">
                You viewed this resource before.
              </p>
            )}
          </div>
        )}

        <footer className="mt-auto flex flex-col gap-2 border-t border-border px-4 py-3 sm:flex-row sm:items-center sm:justify-between sm:px-5">
          <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
            {attribution && <span>{attribution}</span>}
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
          <div className="flex shrink-0 items-center gap-1.5">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => onOpen(book)}
              aria-label={`View details for ${book.title}`}
            >
              Details
            </Button>
            <ResourceSaveButton
              resourceType="book"
              provider={book.provider}
              providerId={book.provider_id}
              title={book.title}
              savedId={saved?.id}
            />
          </div>
        </footer>
      </article>
    </li>
  );
}
