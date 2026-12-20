import { useMemo, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { BookOpenCheck, Copy, RefreshCw, Sparkles, Trash2 } from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { ErrorState } from '@/components/common/ErrorState';
import { Spinner } from '@/components/common/Spinner';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { useDocumentSummaries, documentSummariesQueryKey } from '@/hooks/useDocuments';
import { useProfile } from '@/hooks/useProfile';
import { api } from '@/services/api';
import type {
  DocumentFileType,
  Language,
  StudyDocument,
  SummaryOut,
  SummaryType,
} from '@/types/api';
import {
  LANGUAGE_LABELS,
  SUMMARY_TYPE_LABELS,
  errorMessage,
  formatDate,
  sourceLocation,
} from '@/utils/materials';

function asString(value: unknown): string {
  return typeof value === 'string' ? value : '';
}

function asStringList(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : [];
}

function asRecords(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value)
    ? value.filter(
        (item): item is Record<string, unknown> => typeof item === 'object' && item !== null,
      )
    : [];
}

function numberOrNull(value: unknown): number | null {
  return typeof value === 'number' ? value : null;
}

function SourceRef({
  fileType,
  pageNumber,
  slideNumber,
}: {
  fileType: DocumentFileType;
  pageNumber: number | null;
  slideNumber: number | null;
}) {
  const location = sourceLocation(fileType, pageNumber, slideNumber);
  if (!location) return null;
  return <Badge tone="primary">{location}</Badge>;
}

function SectionCards({
  sections,
  fileType,
  showSources = false,
}: {
  sections: Record<string, unknown>[];
  fileType: DocumentFileType;
  showSources?: boolean;
}) {
  return (
    <div className="space-y-3">
      {sections.map((section, index) => {
        const heading = asString(section.heading);
        const summary = asString(section.summary);
        const points = asStringList(section.key_points);
        return (
          <div key={`${heading}-${index}`} className="rounded-xl border border-border bg-bg/40 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="text-sm font-semibold text-fg">{heading}</h4>
              {showSources && (
                <SourceRef
                  fileType={fileType}
                  pageNumber={numberOrNull(section.page_number)}
                  slideNumber={numberOrNull(section.slide_number)}
                />
              )}
            </div>
            {summary && <p className="mt-1.5 text-sm leading-relaxed text-muted">{summary}</p>}
            {points.length > 0 && (
              <ul className="mt-2.5 space-y-1.5">
                {points.map((point, pointIndex) => (
                  <li key={pointIndex} className="flex gap-2 text-sm text-fg">
                    <span
                      className="mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full bg-primary/70"
                      aria-hidden="true"
                    />
                    <span className="min-w-0 flex-1">{point}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        );
      })}
    </div>
  );
}

export function SummaryContent({
  summaryType,
  content,
  fileType,
}: {
  summaryType: SummaryType;
  content: Record<string, unknown>;
  fileType: DocumentFileType;
}) {
  if (summaryType === 'short') {
    const title = asString(content.title);
    const overview = asString(content.overview);
    const points = asStringList(content.key_points);
    return (
      <div className="space-y-3">
        <h3 className="text-lg font-semibold text-fg">{title}</h3>
        <p className="text-sm leading-relaxed text-fg/90">{overview}</p>
        <div>
          <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted">
            Key points
          </p>
          <ul className="space-y-1.5">
            {points.map((point, index) => (
              <li key={index} className="flex gap-2 text-sm text-fg">
                <span
                  className="mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full bg-primary"
                  aria-hidden="true"
                />
                <span className="min-w-0 flex-1">{point}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    );
  }

  if (summaryType === 'detailed') {
    return (
      <div className="space-y-4">
        <h3 className="text-lg font-semibold text-fg">{asString(content.title)}</h3>
        <p className="text-sm leading-relaxed text-fg/90">{asString(content.overview)}</p>
        <SectionCards sections={asRecords(content.sections)} fileType={fileType} />
      </div>
    );
  }

  if (summaryType === 'section') {
    return <SectionCards sections={asRecords(content.sections)} fileType={fileType} />;
  }

  if (summaryType === 'key_points') {
    const items = asRecords(content.key_points);
    return (
      <div className="space-y-3">
        <h3 className="text-lg font-semibold text-fg">{asString(content.title)}</h3>
        <ul className="space-y-2.5">
          {items.map((item, index) => (
            <li
              key={index}
              className="flex items-start justify-between gap-3 rounded-xl border border-border bg-bg/40 px-3.5 py-3"
            >
              <span className="flex min-w-0 flex-1 gap-2.5 text-sm text-fg">
                <span
                  className="mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full bg-primary"
                  aria-hidden="true"
                />
                <span>{asString(item.text)}</span>
              </span>
              <SourceRef
                fileType={fileType}
                pageNumber={numberOrNull(item.page_number)}
                slideNumber={numberOrNull(item.slide_number)}
              />
            </li>
          ))}
        </ul>
      </div>
    );
  }

  if (summaryType === 'definitions') {
    const items = asRecords(content.definitions);
    return (
      <div className="space-y-3">
        <h3 className="text-lg font-semibold text-fg">{asString(content.title)}</h3>
        <dl className="space-y-2.5">
          {items.map((item, index) => (
            <div key={index} className="rounded-xl border border-border bg-bg/40 px-3.5 py-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <dt className="text-sm font-semibold text-fg">{asString(item.term)}</dt>
                <SourceRef
                  fileType={fileType}
                  pageNumber={numberOrNull(item.page_number)}
                  slideNumber={numberOrNull(item.slide_number)}
                />
              </div>
              <dd className="mt-1.5 text-sm leading-relaxed text-muted">
                {asString(item.definition)}
              </dd>
            </div>
          ))}
        </dl>
      </div>
    );
  }

  // revision_notes
  const quickReview = asStringList(content.quick_review);
  const sections = asRecords(content.sections);
  return (
    <div className="space-y-4">
      <h3 className="text-lg font-semibold text-fg">{asString(content.title)}</h3>
      {quickReview.length > 0 && (
        <div className="rounded-xl border border-primary/20 bg-primary/5 p-4">
          <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-primary">
            Quick review
          </p>
          <ul className="space-y-1.5">
            {quickReview.map((note, index) => (
              <li key={index} className="flex gap-2 text-sm text-fg">
                <span
                  className="mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full bg-primary"
                  aria-hidden="true"
                />
                <span className="min-w-0 flex-1">{note}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="space-y-3">
        {sections.map((section, index) => (
          <div key={index} className="rounded-xl border border-border bg-bg/40 p-4">
            <h4 className="text-sm font-semibold text-fg">{asString(section.heading)}</h4>
            <ul className="mt-2 space-y-1.5">
              {asStringList(section.notes).map((note, noteIndex) => (
                <li key={noteIndex} className="flex gap-2 text-sm text-muted">
                  <span
                    className="mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full bg-muted/70"
                    aria-hidden="true"
                  />
                  <span className="min-w-0 flex-1">{note}</span>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </div>
  );
}

export function summaryToPlainText(summary: SummaryOut): string {
  const content = summary.content;
  const lines: string[] = [];
  const pushList = (label: string, values: string[]) => {
    if (values.length === 0) return;
    lines.push('', `${label}:`);
    for (const value of values) lines.push(`- ${value}`);
  };
  const pushSections = (sections: Record<string, unknown>[]) => {
    for (const section of sections) {
      lines.push('', asString(section.heading));
      const text = asString(section.summary);
      if (text) lines.push(text);
      for (const point of asStringList(section.key_points)) lines.push(`- ${point}`);
      for (const note of asStringList(section.notes)) lines.push(`- ${note}`);
    }
  };

  const title = asString(content.title);
  if (title) lines.push(title);

  switch (summary.summary_type) {
    case 'short':
      if (content.overview) lines.push('', asString(content.overview));
      pushList('Key points', asStringList(content.key_points));
      break;
    case 'detailed':
      if (content.overview) lines.push('', asString(content.overview));
      pushSections(asRecords(content.sections));
      break;
    case 'section':
      pushSections(asRecords(content.sections));
      break;
    case 'key_points':
      pushList(
        'Key points',
        asRecords(content.key_points).map((item) => asString(item.text)),
      );
      break;
    case 'definitions':
      lines.push('');
      for (const item of asRecords(content.definitions)) {
        lines.push(`${asString(item.term)}: ${asString(item.definition)}`);
      }
      break;
    case 'revision_notes':
      pushList('Quick review', asStringList(content.quick_review));
      for (const section of asRecords(content.sections)) {
        lines.push('', asString(section.heading));
        for (const note of asStringList(section.notes)) lines.push(`- ${note}`);
      }
      break;
  }
  return lines.join('\n').trim();
}

interface SummaryPanelProps {
  document: StudyDocument;
  types: SummaryType[];
}

export function SummaryPanel({ document, types }: SummaryPanelProps) {
  const { session, userId } = useAuth();
  const token = session?.access_token ?? null;
  const queryClient = useQueryClient();
  const toast = useToast();
  const { data: profile } = useProfile();

  const [selectedType, setSelectedType] = useState<SummaryType>(types[0] ?? 'short');
  const [language, setLanguage] = useState<Language>(profile?.preferred_language ?? 'en');
  const [confirmingDelete, setConfirmingDelete] = useState(false);

  const summariesQuery = useDocumentSummaries(document.id);
  const summaries = useMemo(
    () => summariesQuery.data?.items ?? [],
    [summariesQuery.data?.items],
  );
  const activeSummary = useMemo(
    () =>
      summaries.find(
        (item) => item.summary_type === selectedType && item.language === language,
      ) ?? null,
    [summaries, selectedType, language],
  );

  const refreshSummaries = () =>
    queryClient.invalidateQueries({
      queryKey: documentSummariesQueryKey(userId, document.id),
    });

  const generateMutation = useMutation({
    mutationFn: (regenerate: boolean) =>
      api.generateSummary(token as string, document.id, {
        summary_type: selectedType,
        language,
        regenerate,
      }),
    onSuccess: (result, regenerate) => {
      void refreshSummaries();
      setConfirmingDelete(false);
      const label = SUMMARY_TYPE_LABELS[selectedType].toLowerCase();
      if (result.cached) {
        toast.info('Saved summary loaded', `Showing your existing ${label}.`);
      } else {
        toast.success(
          regenerate ? 'Summary regenerated' : 'Summary generated',
          `${SUMMARY_TYPE_LABELS[selectedType]} in ${LANGUAGE_LABELS[language]} is ready.`,
        );
      }
    },
    onError: (error) => {
      toast.error('Could not generate material', errorMessage(error));
    },
  });

  const deleteMutation = useMutation({
    mutationFn: () => api.deleteSummary(token as string, document.id, activeSummary?.id ?? ''),
    onSuccess: () => {
      void refreshSummaries();
      setConfirmingDelete(false);
      toast.success('Saved material deleted');
    },
    onError: (error) => toast.error('Could not delete material', errorMessage(error)),
  });

  const busy = generateMutation.isPending || deleteMutation.isPending;

  const handleCopy = async () => {
    if (!activeSummary) return;
    const text = summaryToPlainText(activeSummary);
    try {
      if (!navigator.clipboard?.writeText) throw new Error('Clipboard unavailable');
      await navigator.clipboard.writeText(text);
      toast.success('Copied to clipboard');
    } catch {
      toast.error('Could not copy', 'Your browser blocked clipboard access.');
    }
  };

  const typeLabel = SUMMARY_TYPE_LABELS[selectedType].toLowerCase();
  const errorFromMutation = generateMutation.error ?? deleteMutation.error;

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-end sm:justify-between">
        {types.length > 1 ? (
          <div>
            <p className="mb-1.5 text-xs font-medium text-muted">Summary style</p>
            <div
              role="group"
              aria-label="Summary type"
              className="inline-flex flex-wrap gap-1 rounded-xl border border-border bg-surface/60 p-1"
            >
              {types.map((type) => (
                <button
                  key={type}
                  type="button"
                  onClick={() => {
                    setSelectedType(type);
                    setConfirmingDelete(false);
                  }}
                  aria-pressed={selectedType === type}
                  className={[
                    'rounded-lg px-3 py-1.5 text-sm font-medium transition-colors',
                    selectedType === type
                      ? 'bg-card text-fg shadow-card'
                      : 'text-muted hover:text-fg',
                  ].join(' ')}
                >
                  {SUMMARY_TYPE_LABELS[type]}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div>
            <h3 className="text-base font-semibold text-fg">{SUMMARY_TYPE_LABELS[selectedType]}</h3>
            <p className="mt-0.5 text-sm text-muted">
              Generated from this document and saved to your account.
            </p>
          </div>
        )}

        <label className="flex items-center gap-2 text-xs font-medium text-muted">
          <span>Language</span>
          <select
            aria-label="Study material language"
            value={language}
            onChange={(event) => {
              setLanguage(event.target.value as Language);
              setConfirmingDelete(false);
            }}
            disabled={busy}
            className="rounded-lg border border-border bg-card px-2.5 py-1.5 text-xs font-medium text-fg focus:border-primary disabled:opacity-60"
          >
            <option value="en">English</option>
            <option value="ta">தமிழ் (Tamil)</option>
          </select>
        </label>
      </div>

      {summariesQuery.isLoading ? (
        <div className="flex items-center gap-2 py-8 text-sm text-muted" role="status">
          <Spinner className="h-4 w-4" />
          Loading saved material…
        </div>
      ) : summariesQuery.isError ? (
        <ErrorState
          title="We couldn't load saved material"
          message={errorMessage(summariesQuery.error)}
          onRetry={() => void summariesQuery.refetch()}
        />
      ) : activeSummary ? (
        <>
          <article className="rounded-2xl border border-border bg-bg/40 p-4 sm:p-5">
            <SummaryContent
              summaryType={activeSummary.summary_type}
              content={activeSummary.content}
              fileType={document.file_type}
            />
          </article>

          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-xs text-muted">
              Saved {formatDate(activeSummary.updated_at)} · {activeSummary.provider} ·{' '}
              {activeSummary.model}
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => void handleCopy()}
                leftIcon={<Copy className="h-3.5 w-3.5" aria-hidden="true" />}
              >
                Copy
              </Button>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => generateMutation.mutate(true)}
                loading={generateMutation.isPending}
                disabled={busy}
                leftIcon={
                  !generateMutation.isPending ? (
                    <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                  ) : undefined
                }
              >
                Regenerate
              </Button>
              {!confirmingDelete ? (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => setConfirmingDelete(true)}
                  disabled={busy}
                  className="text-muted hover:text-error"
                  leftIcon={<Trash2 className="h-3.5 w-3.5" aria-hidden="true" />}
                >
                  Delete
                </Button>
              ) : (
                <span className="inline-flex items-center gap-1.5 rounded-lg border border-error/30 bg-error/5 px-2 py-1 text-xs text-fg">
                  Delete this saved material?
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    className="h-7 px-2 text-xs"
                    onClick={() => setConfirmingDelete(false)}
                    disabled={busy}
                  >
                    Cancel
                  </Button>
                  <Button
                    type="button"
                    variant="danger"
                    size="sm"
                    className="h-7 px-2 text-xs"
                    onClick={() => deleteMutation.mutate()}
                    loading={deleteMutation.isPending}
                  >
                    Confirm
                  </Button>
                </span>
              )}
            </div>
          </div>
        </>
      ) : (
        <div className="rounded-2xl border border-dashed border-border px-5 py-8 text-center">
          <span className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-full bg-primary/10 text-primary">
            {selectedType === 'section' ? (
              <BookOpenCheck className="h-5 w-5" aria-hidden="true" />
            ) : (
              <Sparkles className="h-5 w-5" aria-hidden="true" />
            )}
          </span>
          <h3 className="text-sm font-semibold text-fg">
            No {typeLabel} in {LANGUAGE_LABELS[language]} yet
          </h3>
          <p className="mx-auto mt-1 max-w-md text-sm text-muted">
            {selectedType === 'section'
              ? 'Section summaries are only available when the document has detectable chapter or slide headings.'
              : 'Generate this study material from the document text with AI. You can regenerate or delete it later.'}
          </p>
          <Button
            type="button"
            className="mt-4"
            onClick={() => generateMutation.mutate(false)}
            loading={generateMutation.isPending}
            disabled={busy}
            leftIcon={!generateMutation.isPending ? <Sparkles className="h-4 w-4" aria-hidden="true" /> : undefined}
          >
            {generateMutation.isPending ? 'Generating…' : `Generate ${typeLabel}`}
          </Button>
        </div>
      )}

      {errorFromMutation && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-xl border border-error/30 bg-error/5 px-3.5 py-2.5 text-sm text-error"
        >
          {errorMessage(errorFromMutation)}
        </div>
      )}
    </div>
  );
}
