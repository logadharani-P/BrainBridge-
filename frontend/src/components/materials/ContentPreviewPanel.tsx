import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ChevronDown, FileSearch } from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { Spinner } from '@/components/common/Spinner';
import { useAuth } from '@/context/AuthContext';
import { documentContentQueryKey } from '@/hooks/useDocuments';
import { api } from '@/services/api';
import type { StudyDocument } from '@/types/api';
import { errorMessage, sourceLocation } from '@/utils/materials';

const PAGE_SIZE = 25;
const MAX_LIMIT = 100;

export function ContentPreviewPanel({ document }: { document: StudyDocument }) {
  const { session, userId } = useAuth();
  const token = session?.access_token ?? null;
  const [limit, setLimit] = useState(PAGE_SIZE);

  const contentQuery = useQuery({
    queryKey: documentContentQueryKey(userId, document.id, limit, 0),
    queryFn: () => api.getDocumentContent(token as string, document.id, { limit, offset: 0 }),
    enabled: Boolean(token && userId),
    staleTime: 30_000,
    retry: 1,
  });

  const data = contentQuery.data;
  const chunks = data?.chunks ?? [];
  const total = data?.total_chunks ?? 0;

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-1 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h3 className="text-base font-semibold text-fg">Extracted content</h3>
          <p className="mt-0.5 text-sm text-muted">
            The text extracted from your file, split into the chunks used for search,
            summaries and citations.
          </p>
        </div>
        {data && (
          <p className="shrink-0 text-xs text-muted">
            {chunks.length} of {total} text chunk{total === 1 ? '' : 's'}
          </p>
        )}
      </div>

      {contentQuery.isLoading ? (
        <div className="flex items-center gap-2 py-8 text-sm text-muted" role="status">
          <Spinner className="h-4 w-4" />
          Loading extracted text…
        </div>
      ) : contentQuery.isError ? (
        <ErrorState
          title="We couldn't load the extracted content"
          message={errorMessage(contentQuery.error)}
          onRetry={() => void contentQuery.refetch()}
        />
      ) : chunks.length === 0 ? (
        <EmptyState
          icon={FileSearch}
          title="No extracted text"
          description="No text chunks were found for this document."
        />
      ) : (
        <>
          <ol className="space-y-3">
            {chunks.map((chunk) => {
              const location = sourceLocation(
                document.file_type,
                chunk.page_number,
                chunk.slide_number,
              );
              return (
                <li
                  key={chunk.chunk_index}
                  className="rounded-2xl border border-border bg-bg/40 p-4"
                  aria-label={`Chunk ${chunk.chunk_index + 1}`}
                >
                  <div className="mb-2 flex flex-wrap items-center gap-2">
                    {location && <Badge tone="primary">{location}</Badge>}
                    {chunk.section_title && <Badge tone="neutral">{chunk.section_title}</Badge>}
                    <span className="text-[11px] text-muted">
                      Chunk {chunk.chunk_index + 1} · {chunk.token_count} tokens
                    </span>
                  </div>
                  <p className="whitespace-pre-wrap break-words text-sm leading-relaxed text-fg">
                    {chunk.content}
                  </p>
                </li>
              );
            })}
          </ol>

          {chunks.length < total && limit < MAX_LIMIT && (
            <div className="flex justify-center">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => setLimit((value) => Math.min(MAX_LIMIT, value + PAGE_SIZE))}
                leftIcon={<ChevronDown className="h-4 w-4" aria-hidden="true" />}
              >
                Load more chunks
              </Button>
            </div>
          )}
          {chunks.length < total && limit >= MAX_LIMIT && (
            <p className="text-center text-xs text-muted">
              Showing the first {MAX_LIMIT} of {total} chunks.
            </p>
          )}
        </>
      )}
    </div>
  );
}
