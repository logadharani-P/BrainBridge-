import { useEffect, useRef, useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import {
  AlertCircle,
  ChevronDown,
  FileText,
  FileUp,
  MessageSquareText,
  Presentation,
  RefreshCw,
  Trash2,
} from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { CardSkeleton } from '@/components/common/Spinner';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { api } from '@/services/api';
import type { DocumentStatus, StudyDocument } from '@/types/api';
import {
  errorMessage,
  formatBytes,
  formatDate,
  isProcessingStatus,
  statusLabel,
  statusTone,
} from '@/utils/materials';

interface DocumentRowProps {
  document: StudyDocument;
  onOpen: (document: StudyDocument) => void;
  onAsk: (document: StudyDocument) => void;
  onChanged: () => void;
  onDeleted: (document: StudyDocument) => void;
}

function DocumentRow({ document, onOpen, onAsk, onChanged, onDeleted }: DocumentRowProps) {
  const { session } = useAuth();
  const token = session?.access_token;
  const toast = useToast();
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const deleteButtonRef = useRef<HTMLButtonElement>(null);
  const cancelDeleteRef = useRef<HTMLButtonElement>(null);
  const confirmWasOpenRef = useRef(false);

  useEffect(() => {
    if (confirmingDelete) {
      confirmWasOpenRef.current = true;
      cancelDeleteRef.current?.focus();
    } else if (confirmWasOpenRef.current) {
      confirmWasOpenRef.current = false;
      deleteButtonRef.current?.focus();
    }
  }, [confirmingDelete]);

  const retryMutation = useMutation({
    mutationFn: () => api.retryDocument(token as string, document.id),
    onSuccess: () => {
      toast.success('Retry started', `${document.filename} is being processed again.`);
      onChanged();
    },
    onError: (error) => toast.error('Could not retry processing', errorMessage(error)),
  });

  const deleteMutation = useMutation({
    mutationFn: () => api.deleteDocument(token as string, document.id),
    onSuccess: () => {
      toast.success('Document deleted', `${document.filename} and its generated study material were removed.`);
      onDeleted(document);
    },
    onError: (error) => toast.error('Could not delete document', errorMessage(error)),
  });

  const Icon = document.file_type === 'pdf' ? FileText : Presentation;
  const processing = isProcessingStatus(document.status);
  const busy = retryMutation.isPending || deleteMutation.isPending;
  const unitCount =
    document.file_type === 'pdf'
      ? document.page_count != null
        ? `${document.page_count} page${document.page_count === 1 ? '' : 's'}`
        : null
      : document.slide_count != null
        ? `${document.slide_count} slide${document.slide_count === 1 ? '' : 's'}`
        : null;

  return (
    <li className="rounded-2xl border border-border bg-card p-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
          <Icon className="h-5 w-5" aria-hidden="true" />
        </span>

        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => onOpen(document)}
              className="max-w-full truncate text-left text-sm font-semibold text-fg hover:text-primary hover:underline"
              aria-label={`Open ${document.filename}`}
            >
              {document.filename}
            </button>
            <Badge tone="neutral">{document.file_type === 'pdf' ? 'PDF' : 'PPTX'}</Badge>
            <Badge tone={statusTone(document.status)}>{statusLabel(document.status)}</Badge>
          </div>

          <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-muted">
            <span>{formatBytes(document.file_size_bytes)}</span>
            {unitCount && <span aria-hidden="true">·</span>}
            {unitCount && <span>{unitCount}</span>}
            {document.status === 'ready' && (
              <>
                <span aria-hidden="true">·</span>
                <span>
                  {document.chunk_count} text chunk{document.chunk_count === 1 ? '' : 's'}
                </span>
              </>
            )}
            <span aria-hidden="true">·</span>
            <span>Added {formatDate(document.created_at)}</span>
          </p>

          {document.status === 'failed' && (
            <p className="mt-2 flex items-start gap-1.5 rounded-lg border border-error/30 bg-error/5 px-2.5 py-1.5 text-xs text-error">
              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span>
                Processing failed
                {document.error_message ? `: ${document.error_message}` : '.'} You can retry
                processing without uploading the file again.
              </span>
            </p>
          )}

          {processing && (
            <p className="mt-2 text-xs text-muted" role="status">
              {statusLabel(document.status)}… this page updates automatically.
            </p>
          )}
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-1.5 sm:justify-end">
          {document.status === 'ready' && (
            <>
              <Button
                type="button"
                size="sm"
                onClick={() => onOpen(document)}
                aria-label={`Study ${document.filename}`}
              >
                Open
              </Button>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => onAsk(document)}
                aria-label={`Ask AI about ${document.filename}`}
                leftIcon={<MessageSquareText className="h-3.5 w-3.5" aria-hidden="true" />}
              >
                Ask AI
              </Button>
            </>
          )}
          {document.status === 'failed' && (
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => retryMutation.mutate()}
              loading={retryMutation.isPending}
              disabled={busy}
              aria-label={`Retry processing ${document.filename}`}
              leftIcon={
                !retryMutation.isPending ? (
                  <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                ) : undefined
              }
            >
              Retry
            </Button>
          )}
          <Button
            ref={deleteButtonRef}
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => setConfirmingDelete(true)}
            disabled={busy || confirmingDelete}
            aria-label={`Delete ${document.filename}`}
            className="text-muted hover:text-error"
            leftIcon={<Trash2 className="h-3.5 w-3.5" aria-hidden="true" />}
          >
            Delete
          </Button>
        </div>
      </div>

      {confirmingDelete && (
        <div
          role="alertdialog"
          aria-label={`Confirm deleting ${document.filename}`}
          className="mt-3 flex flex-col gap-3 rounded-xl border border-error/30 bg-error/5 p-3.5 sm:flex-row sm:items-center sm:justify-between"
          onKeyDown={(event) => {
            if (event.key === 'Escape' && !deleteMutation.isPending) {
              setConfirmingDelete(false);
            }
          }}
        >
          <p className="text-sm text-fg">
            Delete <span className="font-semibold">{document.filename}</span>? Its extracted
            text, summaries, flashcards and practice questions will be permanently removed.
          </p>
          <div className="flex shrink-0 items-center gap-2">
            <Button
              ref={cancelDeleteRef}
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => setConfirmingDelete(false)}
              disabled={deleteMutation.isPending}
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant="danger"
              size="sm"
              onClick={() => deleteMutation.mutate()}
              loading={deleteMutation.isPending}
            >
              Confirm delete
            </Button>
          </div>
        </div>
      )}
    </li>
  );
}

interface DocumentListProps {
  documents: StudyDocument[];
  total: number;
  limit: number;
  isLoading: boolean;
  isError: boolean;
  error: unknown;
  onRetryLoad: () => void;
  statusFilter: DocumentStatus | '';
  onStatusFilterChange: (value: DocumentStatus | '') => void;
  onOpen: (document: StudyDocument) => void;
  onAsk: (document: StudyDocument) => void;
  onChanged: () => void;
  onDeleted: (document: StudyDocument) => void;
  onLoadMore: () => void;
  canLoadMore: boolean;
  isLoadingMore: boolean;
}

export function DocumentList({
  documents,
  total,
  isLoading,
  isError,
  error,
  onRetryLoad,
  statusFilter,
  onStatusFilterChange,
  onOpen,
  onAsk,
  onChanged,
  onDeleted,
  onLoadMore,
  canLoadMore,
  isLoadingMore,
}: DocumentListProps) {
  return (
    <section aria-labelledby="library-heading" className="surface-card p-5 sm:p-6">
      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 id="library-heading" className="text-base font-semibold text-fg">
            My Study Materials
          </h2>
          <p className="mt-0.5 text-sm text-muted">
            {total > 0
              ? `${total} document${total === 1 ? '' : 's'} in your private library`
              : 'Your uploaded documents will appear here.'}
          </p>
        </div>
        <label className="flex items-center gap-2 text-xs font-medium text-muted">
          <span>Show</span>
          <select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(event) => onStatusFilterChange(event.target.value as DocumentStatus | '')}
            className="rounded-lg border border-border bg-card px-2.5 py-1.5 text-xs font-medium text-fg focus:border-primary"
          >
            <option value="">All statuses</option>
            <option value="ready">Ready</option>
            <option value="failed">Failed</option>
          </select>
        </label>
      </div>

      {isLoading ? (
        <div className="space-y-3" aria-busy="true" aria-label="Loading study materials">
          <CardSkeleton />
          <CardSkeleton />
        </div>
      ) : isError ? (
        <ErrorState
          title="We couldn't load your study materials"
          message={errorMessage(error)}
          onRetry={onRetryLoad}
        />
      ) : documents.length === 0 ? (
        <EmptyState
          icon={FileUp}
          title={statusFilter ? 'No matching documents' : 'No study materials yet'}
          description={
            statusFilter
              ? `You have no documents with the "${statusLabel(statusFilter)}" status.`
              : 'Upload your first PDF or PPTX file above. BrainBridge will extract its text, create searchable embeddings, and build summaries, flashcards and practice questions from it.'
          }
        />
      ) : (
        <>
          <ul className="space-y-3">
            {documents.map((document) => (
              <DocumentRow
                key={document.id}
                document={document}
                onOpen={onOpen}
                onAsk={onAsk}
                onChanged={onChanged}
                onDeleted={onDeleted}
              />
            ))}
          </ul>
          {canLoadMore && (
            <div className="mt-4 flex justify-center">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={onLoadMore}
                loading={isLoadingMore}
                leftIcon={!isLoadingMore ? <ChevronDown className="h-4 w-4" aria-hidden="true" /> : undefined}
              >
                Load more documents
              </Button>
            </div>
          )}
          {!canLoadMore && documents.length < total && (
            <p className="mt-3 text-center text-xs text-muted">
              Showing {documents.length} of {total} documents.
            </p>
          )}
        </>
      )}
    </section>
  );
}
