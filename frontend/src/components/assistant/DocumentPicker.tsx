import { Link } from 'react-router-dom';
import {
  BookOpenCheck,
  ChevronDown,
  FileText,
  Presentation,
  X,
} from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { ErrorState } from '@/components/common/ErrorState';
import { Spinner } from '@/components/common/Spinner';
import { useReadyDocuments } from '@/hooks/useDocuments';
import type { StudyDocument } from '@/types/api';
import { errorMessage, sourceLocation } from '@/utils/materials';

interface DocumentPickerProps {
  selectedIds: string[];
  onChange: (ids: string[]) => void;
  open: boolean;
  onToggle: () => void;
  disabled?: boolean;
}

function unitLabel(document: StudyDocument): string | null {
  if (document.file_type === 'pdf' && document.page_count != null) {
    return `${document.page_count} page${document.page_count === 1 ? '' : 's'}`;
  }
  if (document.slide_count != null) {
    return `${document.slide_count} slide${document.slide_count === 1 ? '' : 's'}`;
  }
  return sourceLocation(document.file_type, null, null);
}

export function DocumentPicker({
  selectedIds,
  onChange,
  open,
  onToggle,
  disabled = false,
}: DocumentPickerProps) {
  const documentsQuery = useReadyDocuments(open);
  const documents = documentsQuery.data?.items ?? [];
  const selectedCount = selectedIds.length;

  const toggleDocument = (documentId: string) => {
    onChange(
      selectedIds.includes(documentId)
        ? selectedIds.filter((id) => id !== documentId)
        : [...selectedIds, documentId],
    );
  };

  const summaryLabel =
    selectedCount === 0
      ? 'General answer (no documents)'
      : selectedCount === 1
        ? 'Grounded in 1 document'
        : `Grounded in ${selectedCount} documents`;

  return (
    <div className="mb-2">
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={onToggle}
          disabled={disabled}
          aria-expanded={open}
          aria-controls="assistant-document-picker"
          className={[
            'inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-60',
            selectedCount > 0
              ? 'border-primary/30 bg-primary/10 text-primary'
              : 'border-border bg-card text-muted hover:text-fg',
          ].join(' ')}
        >
          <BookOpenCheck className="h-3.5 w-3.5" aria-hidden="true" />
          {summaryLabel}
          <ChevronDown
            className={`h-3.5 w-3.5 transition-transform ${open ? 'rotate-180' : ''}`}
            aria-hidden="true"
          />
        </button>

        {selectedCount > 0 && (
          <button
            type="button"
            onClick={() => onChange([])}
            disabled={disabled}
            className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium text-muted transition-colors hover:text-error disabled:cursor-not-allowed disabled:opacity-60"
          >
            <X className="h-3 w-3" aria-hidden="true" />
            Clear selection
          </button>
        )}
      </div>

      {open && (
        <div
          id="assistant-document-picker"
          className="mt-2 rounded-xl border border-border bg-card p-3"
        >
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <p className="text-xs font-semibold text-fg">
                Ground answers in your study materials
              </p>
              <p className="mt-0.5 text-[11px] text-muted">
                Select one or more ready documents. Answers cite the exact page or slide,
                and follow-up messages keep this selection until you change it.
              </p>
            </div>
          </div>

          {documentsQuery.isLoading ? (
            <div className="flex items-center gap-2 py-4 text-xs text-muted" role="status">
              <Spinner className="h-3.5 w-3.5" />
              Loading your ready documents…
            </div>
          ) : documentsQuery.isError ? (
            <div className="mt-2">
              <ErrorState
                title="We couldn't load your documents"
                message={errorMessage(documentsQuery.error)}
                onRetry={() => void documentsQuery.refetch()}
              />
            </div>
          ) : documents.length === 0 ? (
            <div className="mt-2 rounded-lg border border-dashed border-border px-3 py-4 text-center">
              <p className="text-xs font-medium text-fg">No ready documents yet</p>
              <p className="mx-auto mt-0.5 max-w-sm text-[11px] text-muted">
                Upload a PDF or PPTX file in My Study Materials and wait until its status is
                Ready. Then it can ground your answers.
              </p>
              <Link
                to="/materials"
                className="mt-2 inline-block text-xs font-semibold text-primary hover:underline"
              >
                Open My Study Materials
              </Link>
            </div>
          ) : (
            <ul className="mt-2 max-h-56 space-y-1.5 overflow-y-auto pr-1">
              {documents.map((document) => {
                const checked = selectedIds.includes(document.id);
                const Icon = document.file_type === 'pdf' ? FileText : Presentation;
                const unit = unitLabel(document);
                return (
                  <li key={document.id}>
                    <label
                      className={[
                        'flex cursor-pointer items-start gap-2.5 rounded-lg border px-2.5 py-2 transition-colors',
                        checked
                          ? 'border-primary/40 bg-primary/5'
                          : 'border-border bg-bg/40 hover:border-primary/30',
                      ].join(' ')}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleDocument(document.id)}
                        disabled={disabled}
                        className="mt-0.5 h-4 w-4 rounded border-border text-primary focus:ring-primary"
                      />
                      <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
                        <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-xs font-medium text-fg">
                          {document.filename}
                        </span>
                        <span className="mt-0.5 flex flex-wrap items-center gap-1.5">
                          <Badge tone="neutral">
                            {document.file_type === 'pdf' ? 'PDF' : 'PPTX'}
                          </Badge>
                          {unit && <span className="text-[11px] text-muted">{unit}</span>}
                          <span className="text-[11px] text-muted">
                            {document.chunk_count} chunk
                            {document.chunk_count === 1 ? '' : 's'}
                          </span>
                        </span>
                      </span>
                    </label>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
