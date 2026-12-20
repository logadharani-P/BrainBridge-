import type { ReactNode } from 'react';

interface MetricCardProps {
  label: string;
  value: string;
  hint: string;
  icon: ReactNode;
  progress?: number;
}

export function MetricCard({ label, value, hint, icon, progress }: MetricCardProps) {
  const clamped = progress === undefined ? undefined : Math.max(0, Math.min(100, progress));

  return (
    <div className="surface-card p-5">
      <div className="flex items-start justify-between gap-3">
        <p className="text-sm font-medium text-muted">{label}</p>
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
          {icon}
        </span>
      </div>
      <p className="mt-2 text-2xl font-semibold tracking-tight text-fg">{value}</p>
      {clamped !== undefined && (
        <div
          className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-surface"
          role="progressbar"
          aria-valuenow={clamped}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label={`${label}: ${clamped}%`}
        >
          <div
            className="h-full rounded-full bg-primary transition-[width] duration-500"
            style={{ width: `${clamped}%` }}
          />
        </div>
      )}
      <p className="mt-3 text-xs leading-relaxed text-muted">{hint}</p>
    </div>
  );
}
