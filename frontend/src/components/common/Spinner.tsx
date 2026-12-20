import { Loader2 } from 'lucide-react';

export function Spinner({ className = 'h-5 w-5' }: { className?: string }) {
  return <Loader2 className={`animate-spin text-primary ${className}`} aria-hidden="true" />;
}

export function PageLoader({ label = 'Loading…' }: { label?: string }) {
  return (
    <div
      className="flex min-h-[50vh] flex-col items-center justify-center gap-3"
      role="status"
      aria-live="polite"
    >
      <Spinner className="h-7 w-7" />
      <p className="text-sm text-muted">{label}</p>
    </div>
  );
}

export function CardSkeleton() {
  return (
    <div className="surface-card animate-pulse p-6">
      <div className="h-4 w-1/3 rounded bg-surface" />
      <div className="mt-3 h-3 w-2/3 rounded bg-surface" />
      <div className="mt-6 h-8 w-24 rounded bg-surface" />
    </div>
  );
}
