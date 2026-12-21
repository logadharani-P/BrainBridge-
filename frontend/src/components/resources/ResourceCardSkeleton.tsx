interface ResourceCardSkeletonProps {
  kind?: 'book' | 'video';
}

export function ResourceCardSkeleton({ kind = 'book' }: ResourceCardSkeletonProps) {
  return (
    <div
      className="surface-card overflow-hidden p-4 sm:p-5"
      aria-hidden="true"
      data-testid="resource-card-skeleton"
    >
      <div className="flex gap-4">
        {kind === 'book' ? (
          <div className="h-32 w-24 shrink-0 animate-pulse rounded-xl bg-surface sm:h-40 sm:w-28" />
        ) : null}
        <div className="min-w-0 flex-1 space-y-2.5">
          {kind === 'video' && (
            <div className="aspect-video w-full animate-pulse rounded-xl bg-surface" />
          )}
          <div className="h-4 w-3/4 animate-pulse rounded bg-surface" />
          <div className="h-3 w-1/2 animate-pulse rounded bg-surface" />
          <div className="h-3 w-2/3 animate-pulse rounded bg-surface" />
          <div className="h-3 w-1/3 animate-pulse rounded bg-surface" />
        </div>
      </div>
      <div className="mt-4 h-8 w-full animate-pulse rounded-lg bg-surface" />
    </div>
  );
}

export function ResourceGridSkeleton({ kind }: { kind: 'book' | 'video' }) {
  return (
    <div
      className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3"
      role="status"
      aria-live="polite"
      aria-busy="true"
    >
      <span className="sr-only">
        {kind === 'book' ? 'Loading books…' : 'Loading videos…'}
      </span>
      {Array.from({ length: 3 }, (_, index) => (
        <ResourceCardSkeleton key={index} kind={kind} />
      ))}
    </div>
  );
}
