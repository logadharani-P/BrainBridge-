import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ClipboardList, History } from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { Card, CardHeader } from '@/components/common/Card';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { Select } from '@/components/common/Select';
import { CardSkeleton } from '@/components/common/Spinner';
import { useAttemptHistory } from '@/hooks/useAssessments';
import type { AttemptHistoryItemOut, AttemptStatus } from '@/types/api';
import {
  ATTEMPT_STATUS_LABELS,
  DIFFICULTY_LABELS,
  SOURCE_TYPE_LABELS,
  formatCompletionTime,
  formatPercentage,
  learningErrorMessage,
  learningErrorTitle,
} from '@/utils/learning';
import { formatDateTime } from '@/utils/resources';

const PAGE_SIZE = 10;

const STATUS_FILTER_OPTIONS = [
  { value: 'all', label: 'All attempts' },
  { value: 'submitted', label: 'Submitted' },
  { value: 'in_progress', label: 'In progress' },
];

export function attemptResultLabel(item: AttemptHistoryItemOut): string {
  if (item.status === 'in_progress') return 'Not submitted';
  if (item.percentage != null) return formatPercentage(item.percentage);
  if (item.needs_review_count > 0) return 'Pending review';
  return 'Not scored yet';
}

export function AttemptHistoryPanel() {
  const [statusFilter, setStatusFilter] = useState<AttemptStatus | 'all'>('all');
  const [offset, setOffset] = useState(0);
  const history = useAttemptHistory({
    status: statusFilter,
    limit: PAGE_SIZE,
    offset,
  });

  const items = history.data?.items ?? [];
  const total = history.data?.total ?? 0;
  const start = total === 0 ? 0 : offset + 1;
  const end = Math.min(offset + items.length, total);
  const hasPrevious = offset > 0;
  const hasNext = offset + PAGE_SIZE < total;

  return (
    <Card>
      <CardHeader
        title="Assessment history"
        description="Every real attempt you start is kept here. Scores appear only after server-side grading."
      />

      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="w-full sm:w-52">
          <Select
            label="Filter by status"
            name="history-status"
            value={statusFilter}
            options={STATUS_FILTER_OPTIONS}
            onChange={(event) => {
              setStatusFilter(event.target.value as AttemptStatus | 'all');
              setOffset(0);
            }}
          />
        </div>
        {total > 0 && (
          <p className="text-xs text-muted" aria-live="polite">
            Showing {start}–{end} of {total} {total === 1 ? 'attempt' : 'attempts'}
          </p>
        )}
      </div>

      {history.isLoading ? (
        <div className="space-y-3" role="status" aria-live="polite" aria-busy="true">
          <span className="sr-only">Loading assessment history…</span>
          <CardSkeleton />
          <CardSkeleton />
        </div>
      ) : history.isError && items.length === 0 ? (
        <ErrorState
          title={learningErrorTitle(history.error, "We couldn't load your assessment history")}
          message={learningErrorMessage(history.error)}
          onRetry={() => void history.refetch()}
        />
      ) : items.length === 0 ? (
        <EmptyState
          icon={History}
          title={statusFilter === 'all' ? 'No attempts yet' : 'No matching attempts'}
          description={
            statusFilter === 'all'
              ? 'Open an assessment and start an attempt. In-progress attempts and graded results will appear here from your real records.'
              : 'No assessment attempts match this status filter. Try a different filter.'
          }
          action={
            statusFilter !== 'all' ? (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => {
                  setStatusFilter('all');
                  setOffset(0);
                }}
              >
                Clear filter
              </Button>
            ) : undefined
          }
        />
      ) : (
        <>
          {history.isError && (
            <div className="mb-3">
              <ErrorState
                title={learningErrorTitle(history.error, "We couldn't refresh your history")}
                message={learningErrorMessage(history.error)}
                onRetry={() => void history.refetch()}
              />
            </div>
          )}

          <ul className="space-y-3" aria-label="Assessment attempts">
            {items.map((item) => {
              const submitted = item.status === 'submitted';
              return (
                <li key={item.attempt_id} className="rounded-xl border border-border p-4">
                  <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge tone={submitted ? 'success' : 'warning'}>
                          {ATTEMPT_STATUS_LABELS[item.status]}
                        </Badge>
                        <Badge tone="neutral">{SOURCE_TYPE_LABELS[item.source_type]}</Badge>
                        <Badge tone="neutral">{DIFFICULTY_LABELS[item.difficulty]}</Badge>
                      </div>
                      <h3 className="mt-2 break-words text-sm font-semibold text-fg">
                        {item.assessment_title}
                      </h3>
                      <p className="mt-1 text-xs text-muted">
                        {item.topics.length > 0
                          ? `Topics: ${item.topics.join(', ')}`
                          : 'General topics'}
                        {' · '}
                        {item.question_count}{' '}
                        {item.question_count === 1 ? 'question' : 'questions'}
                      </p>
                      <p className="mt-1 text-xs text-muted">
                        {submitted && item.submitted_at
                          ? `Submitted ${formatDateTime(item.submitted_at)}`
                          : `Started ${formatDateTime(item.started_at)}`}
                        {submitted && (
                          <>
                            {' · '}
                            Answered {item.answered_count}/{item.question_count}
                            {' · '}
                            {item.correct_count} correct
                            {item.needs_review_count > 0 &&
                              ` · ${item.needs_review_count} needs review`}
                            {' · '}
                            {formatCompletionTime(item.completion_time_seconds)}
                          </>
                        )}
                      </p>
                      {submitted && item.xp_awarded > 0 && (
                        <p className="mt-1 text-xs font-medium text-primary">
                          +{item.xp_awarded} XP awarded
                        </p>
                      )}
                    </div>

                    <div className="flex shrink-0 flex-col items-start gap-2 sm:items-end">
                      {submitted && (
                        <span className="text-sm font-semibold text-fg">
                          {attemptResultLabel(item)}
                        </span>
                      )}
                      {submitted ? (
                        <Link
                          to={`/assessments/${item.assessment_id}/results/${item.attempt_id}`}
                          className="inline-flex items-center rounded-lg border border-border bg-card px-3 py-1.5 text-xs font-medium text-fg transition-colors hover:bg-surface"
                          aria-label={`View results for ${item.assessment_title}`}
                        >
                          View results
                        </Link>
                      ) : (
                        <Link
                          to={`/assessments/${item.assessment_id}?attempt=${item.attempt_id}`}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 text-xs font-medium text-primary-fg transition-colors hover:bg-primary-hover"
                          aria-label={`Resume attempt for ${item.assessment_title}`}
                        >
                          <ClipboardList className="h-3.5 w-3.5" aria-hidden="true" />
                          Resume attempt
                        </Link>
                      )}
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>

          {(hasPrevious || hasNext) && (
            <nav
              aria-label="Assessment history pagination"
              className="mt-4 flex items-center justify-between gap-3"
            >
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={!hasPrevious}
                onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
              >
                Previous page
              </Button>
              <span className="text-xs text-muted">
                Page {Math.floor(offset / PAGE_SIZE) + 1} of{' '}
                {Math.max(1, Math.ceil(total / PAGE_SIZE))}
              </span>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={!hasNext}
                onClick={() => setOffset(offset + PAGE_SIZE)}
              >
                Next page
              </Button>
            </nav>
          )}
        </>
      )}
    </Card>
  );
}
