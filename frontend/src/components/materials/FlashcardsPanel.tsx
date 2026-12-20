import { useMemo, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import {
  ChevronLeft,
  ChevronRight,
  Eye,
  EyeOff,
  Layers,
  Plus,
  Trash2,
} from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { Spinner } from '@/components/common/Spinner';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { documentFlashcardsQueryKey, useDocumentFlashcards } from '@/hooks/useDocuments';
import { useProfile } from '@/hooks/useProfile';
import { api } from '@/services/api';
import type { Language, StudyDocument } from '@/types/api';
import { errorMessage, sourceLocation } from '@/utils/materials';

export function FlashcardsPanel({ document }: { document: StudyDocument }) {
  const { session, userId } = useAuth();
  const token = session?.access_token ?? null;
  const queryClient = useQueryClient();
  const toast = useToast();
  const { data: profile } = useProfile();

  const [count, setCount] = useState(10);
  const [language, setLanguage] = useState<Language>(profile?.preferred_language ?? 'en');
  const [index, setIndex] = useState(0);
  const [revealed, setRevealed] = useState(false);

  const cardsQuery = useDocumentFlashcards(document.id);
  const cards = useMemo(() => cardsQuery.data?.items ?? [], [cardsQuery.data?.items]);
  const safeIndex = cards.length === 0 ? 0 : Math.min(index, cards.length - 1);
  const current = cards[safeIndex] ?? null;

  const refresh = () =>
    queryClient.invalidateQueries({
      queryKey: documentFlashcardsQueryKey(userId, document.id),
    });

  const generateMutation = useMutation({
    mutationFn: () =>
      api.generateFlashcards(token as string, document.id, { count, language }),
    onSuccess: (result) => {
      void refresh();
      setIndex(0);
      setRevealed(false);
      const parts = [`${result.created_count} new flashcard${result.created_count === 1 ? '' : 's'} added`];
      if (result.skipped_count > 0) {
        parts.push(`${result.skipped_count} duplicate${result.skipped_count === 1 ? '' : 's'} skipped`);
      }
      toast.success('Flashcards ready', `${parts.join(' · ')}.`);
    },
    onError: (error) => toast.error('Could not generate flashcards', errorMessage(error)),
  });

  const deleteMutation = useMutation({
    mutationFn: (cardId: string) => api.deleteFlashcard(token as string, document.id, cardId),
    onSuccess: () => {
      void refresh();
      setRevealed(false);
      toast.success('Flashcard deleted');
    },
    onError: (error) => toast.error('Could not delete flashcard', errorMessage(error)),
  });

  const busy = generateMutation.isPending || deleteMutation.isPending;
  const source = current
    ? sourceLocation(document.file_type, current.page_number, current.slide_number)
    : null;

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-end sm:justify-between">
        <div>
          <h3 className="text-base font-semibold text-fg">Flashcards</h3>
          <p className="mt-0.5 text-sm text-muted">
            Active-recall cards grounded in this document. Duplicate questions are skipped.
          </p>
        </div>

        <div className="flex flex-wrap items-end gap-2">
          <label className="text-xs font-medium text-muted">
            <span className="mb-1 block">Cards</span>
            <select
              aria-label="Number of flashcards"
              value={count}
              onChange={(event) => setCount(Number(event.target.value))}
              disabled={busy}
              className="rounded-lg border border-border bg-card px-2.5 py-1.5 text-xs font-medium text-fg focus:border-primary disabled:opacity-60"
            >
              {[5, 10, 15, 20].map((value) => (
                <option key={value} value={value}>
                  {value}
                </option>
              ))}
            </select>
          </label>
          <label className="text-xs font-medium text-muted">
            <span className="mb-1 block">Language</span>
            <select
              aria-label="Flashcard language"
              value={language}
              onChange={(event) => setLanguage(event.target.value as Language)}
              disabled={busy}
              className="rounded-lg border border-border bg-card px-2.5 py-1.5 text-xs font-medium text-fg focus:border-primary disabled:opacity-60"
            >
              <option value="en">English</option>
              <option value="ta">தமிழ் (Tamil)</option>
            </select>
          </label>
          <Button
            type="button"
            onClick={() => generateMutation.mutate()}
            loading={generateMutation.isPending}
            disabled={busy}
            leftIcon={!generateMutation.isPending ? <Plus className="h-4 w-4" aria-hidden="true" /> : undefined}
          >
            {generateMutation.isPending
              ? 'Generating…'
              : cards.length > 0
                ? 'Generate more'
                : 'Generate flashcards'}
          </Button>
        </div>
      </div>

      {cardsQuery.isLoading ? (
        <div className="flex items-center gap-2 py-8 text-sm text-muted" role="status">
          <Spinner className="h-4 w-4" />
          Loading flashcards…
        </div>
      ) : cardsQuery.isError ? (
        <ErrorState
          title="We couldn't load your flashcards"
          message={errorMessage(cardsQuery.error)}
          onRetry={() => void cardsQuery.refetch()}
        />
      ) : cards.length === 0 || !current ? (
        <EmptyState
          icon={Layers}
          title="No flashcards yet"
          description="Generate flashcards from this document, then study them one card at a time: try to recall the answer before revealing it."
        />
      ) : (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
            <span className="font-medium" role="status" aria-live="polite">
              Card {safeIndex + 1} of {cards.length}
            </span>
            <span className="hidden items-center gap-2 sm:flex" aria-hidden="true">
              {cards.map((card, cardIndex) => (
                <span
                  key={card.id}
                  className={[
                    'h-1.5 rounded-full transition-all',
                    cardIndex === safeIndex ? 'w-5 bg-primary' : 'w-1.5 bg-border',
                  ].join(' ')}
                />
              ))}
            </span>
          </div>

          <article
            aria-label={`Flashcard ${safeIndex + 1} of ${cards.length}`}
            className="rounded-2xl border border-border bg-bg/40 p-5 sm:p-6"
          >
            <div className="flex flex-wrap items-center gap-2">
              {current.topic && <Badge tone="neutral">{current.topic}</Badge>}
              {source && <Badge tone="primary">{source}</Badge>}
            </div>

            <h4 className="mt-3 text-base font-semibold leading-relaxed text-fg">
              {current.question}
            </h4>

            {revealed ? (
              <div className="mt-4 space-y-3 border-t border-border pt-4">
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wide text-muted">Answer</p>
                  <p className="mt-1 text-sm leading-relaxed text-fg">{current.answer}</p>
                </div>
                {current.explanation && (
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-wide text-muted">
                      Explanation
                    </p>
                    <p className="mt-1 text-sm leading-relaxed text-muted">
                      {current.explanation}
                    </p>
                  </div>
                )}
              </div>
            ) : (
              <p className="mt-4 text-sm text-muted">
                Try to answer from memory, then reveal the answer to check yourself.
              </p>
            )}

            <div className="mt-5 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => setRevealed((value) => !value)}
                  aria-label={revealed ? 'Hide answer' : 'Show answer'}
                  leftIcon={
                    revealed ? (
                      <EyeOff className="h-3.5 w-3.5" aria-hidden="true" />
                    ) : (
                      <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                    )
                  }
                >
                  {revealed ? 'Hide answer' : 'Show answer'}
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => deleteMutation.mutate(current.id)}
                  loading={deleteMutation.isPending}
                  disabled={busy}
                  aria-label={`Delete flashcard ${safeIndex + 1}`}
                  className="text-muted hover:text-error"
                  leftIcon={
                    !deleteMutation.isPending ? (
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    ) : undefined
                  }
                >
                  Delete card
                </Button>
              </div>

              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => {
                    setIndex(Math.max(0, safeIndex - 1));
                    setRevealed(false);
                  }}
                  disabled={safeIndex === 0 || busy}
                  aria-label="Previous flashcard"
                  leftIcon={<ChevronLeft className="h-4 w-4" aria-hidden="true" />}
                >
                  Previous
                </Button>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => {
                    setIndex(Math.min(cards.length - 1, safeIndex + 1));
                    setRevealed(false);
                  }}
                  disabled={safeIndex >= cards.length - 1 || busy}
                  aria-label="Next flashcard"
                >
                  Next
                  <ChevronRight className="h-4 w-4" aria-hidden="true" />
                </Button>
              </div>
            </div>
          </article>
        </div>
      )}

      {generateMutation.error && (
        <div
          role="alert"
          className="rounded-xl border border-error/30 bg-error/5 px-3.5 py-2.5 text-sm text-error"
        >
          {errorMessage(generateMutation.error)}
        </div>
      )}
    </div>
  );
}
