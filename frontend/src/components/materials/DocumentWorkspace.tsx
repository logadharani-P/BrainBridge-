import { useCallback, useEffect, useRef, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import {
  AlertCircle,
  ArrowLeft,
  Bookmark,
  BookOpen,
  CheckCircle2,
  ClipboardList,
  FileSearch,
  FileText,
  Layers,
  Loader2,
  MessageSquareText,
  Presentation,
  RefreshCw,
  Sparkles,
} from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { useDocumentStatus } from '@/hooks/useDocuments';
import { api } from '@/services/api';
import type { DocumentStatus, StudyDocument } from '@/types/api';
import {
  PROCESSING_STAGES,
  errorMessage,
  formatBytes,
  formatDate,
  isProcessingStatus,
  statusLabel,
  statusTone,
} from '@/utils/materials';

import { ContentPreviewPanel } from './ContentPreviewPanel';
import { FlashcardsPanel } from './FlashcardsPanel';
import { PracticeQuizPanel } from './PracticeQuizPanel';
import { SummaryPanel } from './SummaryPanel';

type TabKey = 'summary' | 'key_points' | 'definitions' | 'revision' | 'flashcards' | 'practice' | 'content';

const TABS: { key: TabKey; label: string; icon: typeof Sparkles }[] = [
  { key: 'summary', label: 'Summary', icon: Sparkles },
  { key: 'key_points', label: 'Key Points', icon: Bookmark },
  { key: 'definitions', label: 'Definitions', icon: BookOpen },
  { key: 'revision', label: 'Revision Notes', icon: BookOpen },
  { key: 'flashcards', label: 'Flashcards', icon: Layers },
  { key: 'practice', label: 'Practice Questions', icon: ClipboardList },
  { key: 'content', label: 'Content Preview', icon: FileSearch },
];

interface DocumentWorkspaceProps {
  document: StudyDocument;
  onBack: () => void;
  onAsk: (document: StudyDocument) => void;
}

function stageIndexFor(status: DocumentStatus): number {
  if (status === 'queued' || status === 'uploaded') return 0;
  if (status === 'extracting') return 1;
  if (status === 'chunking') return 2;
  if (status === 'embedding') return 3;
  if (status === 'ready') return 4;
  return -1;
}

export function DocumentWorkspace({ document, onBack, onAsk }: DocumentWorkspaceProps) {
  const { session } = useAuth();
  const token = session?.access_token ?? null;
  const queryClient = useQueryClient();
  const toast = useToast();
  const [activeTab, setActiveTab] = useState<TabKey>('summary');

  const statusQuery = useDocumentStatus(document.id);
  const live = statusQuery.data;
  const status: DocumentStatus = live?.status ?? document.status;
  const chunkCount = live?.chunk_count ?? document.chunk_count;
  const pageCount = live?.page_count ?? document.page_count;
  const slideCount = live?.slide_count ?? document.slide_count;
  const failureMessage = live?.error_message ?? document.error_message;

  const lastStatusRef = useRef<DocumentStatus>(status);
  useEffect(() => {
    if (lastStatusRef.current === status) return;
    lastStatusRef.current = status;
    if (status === 'ready' || status === 'failed') {
      void queryClient.invalidateQueries({ queryKey: ['documents'] });
    }
  }, [status, queryClient]);

  const retryMutation = useMutation({
    mutationFn: () => api.retryDocument(token as string, document.id),
    onSuccess: () => {
      toast.success('Retry started', `${document.filename} is being processed again.`);
      void queryClient.invalidateQueries({ queryKey: ['documents'] });
      void statusQuery.refetch();
    },
    onError: (error) => toast.error('Could not retry processing', errorMessage(error)),
  });

  const handleBack = useCallback(() => onBack(), [onBack]);
  const Icon = document.file_type === 'pdf' ? FileText : Presentation;
  const unitCount =
    document.file_type === 'pdf'
      ? pageCount != null
        ? `${pageCount} page${pageCount === 1 ? '' : 's'}`
        : null
      : slideCount != null
        ? `${slideCount} slide${slideCount === 1 ? '' : 's'}`
        : null;

  const processing = isProcessingStatus(status);
  const currentStage = stageIndexFor(status);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button
          type="button"
          onClick={handleBack}
          className="inline-flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-sm font-medium text-muted transition-colors hover:bg-surface hover:text-fg"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          All study materials
        </button>
        {status === 'ready' && (
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={() => onAsk(document)}
            leftIcon={<MessageSquareText className="h-3.5 w-3.5" aria-hidden="true" />}
          >
            Ask AI about this document
          </Button>
        )}
      </div>

      <section aria-label="Document details" className="surface-card p-5 sm:p-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start">
          <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
            <Icon className="h-6 w-6" aria-hidden="true" />
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="min-w-0 break-words text-lg font-semibold text-fg">
                {document.filename}
              </h1>
              <Badge tone="neutral">{document.file_type === 'pdf' ? 'PDF' : 'PPTX'}</Badge>
              <Badge tone={statusTone(status)}>{statusLabel(status)}</Badge>
            </div>
            <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-muted">
              <span>{formatBytes(document.file_size_bytes)}</span>
              {unitCount && (
                <>
                  <span aria-hidden="true">·</span>
                  <span>{unitCount}</span>
                </>
              )}
              {status === 'ready' && (
                <>
                  <span aria-hidden="true">·</span>
                  <span>
                    {chunkCount} text chunk{chunkCount === 1 ? '' : 's'}
                  </span>
                </>
              )}
              <span aria-hidden="true">·</span>
              <span>Added {formatDate(document.created_at)}</span>
            </p>
          </div>
        </div>
      </section>

      {status === 'failed' ? (
        <section
          aria-label="Processing failed"
          className="surface-card flex flex-col items-start gap-4 p-5 sm:p-6"
        >
          <div className="flex items-start gap-3">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-error/10 text-error">
              <AlertCircle className="h-5 w-5" aria-hidden="true" />
            </span>
            <div>
              <h2 className="text-base font-semibold text-fg">Processing failed</h2>
              <p className="mt-1 text-sm text-muted">
                {failureMessage ||
                  'This document could not be processed. Retry processing without uploading the file again.'}
              </p>
              <p className="mt-1 text-xs text-muted">
                Possible causes include an unsupported PDF (for example a scanned image-only or
                password-protected file) or a temporary AI service problem.
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              onClick={() => retryMutation.mutate()}
              loading={retryMutation.isPending}
              leftIcon={
                !retryMutation.isPending ? (
                  <RefreshCw className="h-4 w-4" aria-hidden="true" />
                ) : undefined
              }
            >
              Retry processing
            </Button>
            <Button type="button" variant="secondary" onClick={handleBack}>
              Back to materials
            </Button>
          </div>
          {retryMutation.error && (
            <p role="alert" className="text-sm text-error">
              {errorMessage(retryMutation.error)}
            </p>
          )}
        </section>
      ) : status !== 'ready' ? (
        <section aria-label="Processing status" className="surface-card p-5 sm:p-6">
          <h2 className="text-base font-semibold text-fg">
            {status === 'deleting' ? 'Deleting document…' : 'Preparing your study material'}
          </h2>
          <p className="mt-1 text-sm text-muted">
            {status === 'deleting'
              ? 'This document is being removed from your library.'
              : 'BrainBridge is extracting the text, splitting it into chunks and creating embeddings. This page checks progress automatically.'}
          </p>

          {processing && (
            <ol className="mt-5 space-y-3">
              {PROCESSING_STAGES.map((stage, index) => {
                const done = currentStage > index;
                const active = currentStage === index;
                const skippedQueued =
                  stage.key === 'uploaded' && (status === 'queued' || status === 'uploaded');
                const activeHere = active || skippedQueued;
                return (
                  <li key={stage.key} className="flex items-center gap-3 text-sm">
                    {done ? (
                      <CheckCircle2 className="h-5 w-5 shrink-0 text-success" aria-hidden="true" />
                    ) : activeHere ? (
                      <Loader2 className="h-5 w-5 shrink-0 animate-spin text-primary" aria-hidden="true" />
                    ) : (
                      <span
                        className="h-5 w-5 shrink-0 rounded-full border-2 border-border"
                        aria-hidden="true"
                      />
                    )}
                    <span
                      className={
                        done || activeHere ? 'font-medium text-fg' : 'text-muted'
                      }
                    >
                      {stage.label}
                    </span>
                    {activeHere && (
                      <span className="text-xs text-muted" role="status">
                        in progress…
                      </span>
                    )}
                  </li>
                );
              })}
            </ol>
          )}
        </section>
      ) : (
        <section className="surface-card p-5 sm:p-6" aria-label="Study workspace">
          <div
            role="tablist"
            aria-label="Document study tools"
            className="mb-5 flex flex-wrap gap-1 overflow-x-auto rounded-xl border border-border bg-surface/50 p-1"
          >
            {TABS.map((tab) => {
              const TabIcon = tab.icon;
              const selected = activeTab === tab.key;
              return (
                <button
                  key={tab.key}
                  id={`tab-${tab.key}`}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  aria-controls={`panel-${tab.key}`}
                  tabIndex={selected ? 0 : -1}
                  onClick={() => setActiveTab(tab.key)}
                  className={[
                    'inline-flex shrink-0 items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors',
                    selected
                      ? 'bg-card text-fg shadow-card'
                      : 'text-muted hover:text-fg',
                  ].join(' ')}
                >
                  <TabIcon className="h-4 w-4" aria-hidden="true" />
                  {tab.label}
                </button>
              );
            })}
          </div>

          <div
            role="tabpanel"
            id={`panel-${activeTab}`}
            aria-labelledby={`tab-${activeTab}`}
            className="animate-fade-in"
          >
            {activeTab === 'summary' && (
              <SummaryPanel key="summary" document={document} types={['short', 'detailed', 'section']} />
            )}
            {activeTab === 'key_points' && (
              <SummaryPanel key="key_points" document={document} types={['key_points']} />
            )}
            {activeTab === 'definitions' && (
              <SummaryPanel key="definitions" document={document} types={['definitions']} />
            )}
            {activeTab === 'revision' && (
              <SummaryPanel key="revision_notes" document={document} types={['revision_notes']} />
            )}
            {activeTab === 'flashcards' && <FlashcardsPanel document={document} />}
            {activeTab === 'practice' && <PracticeQuizPanel document={document} />}
            {activeTab === 'content' && <ContentPreviewPanel document={document} />}
          </div>
        </section>
      )}
    </div>
  );
}
