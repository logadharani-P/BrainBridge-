import { useRef, type KeyboardEvent } from 'react';

export interface ResourceTabOption {
  id: string;
  label: string;
  count?: number | null;
}

interface ResourceTabsProps {
  idPrefix: string;
  label: string;
  options: readonly ResourceTabOption[];
  activeId: string;
  onChange: (id: string) => void;
}

export function ResourceTabs({
  idPrefix,
  label,
  options,
  activeId,
  onChange,
}: ResourceTabsProps) {
  const buttonRefs = useRef<(HTMLButtonElement | null)[]>([]);

  const handleKeyDown = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    if (
      event.key !== 'ArrowRight' &&
      event.key !== 'ArrowLeft' &&
      event.key !== 'Home' &&
      event.key !== 'End'
    ) {
      return;
    }
    event.preventDefault();
    let nextIndex = index;
    if (event.key === 'ArrowRight') nextIndex = (index + 1) % options.length;
    if (event.key === 'ArrowLeft') nextIndex = (index - 1 + options.length) % options.length;
    if (event.key === 'Home') nextIndex = 0;
    if (event.key === 'End') nextIndex = options.length - 1;
    const next = options[nextIndex];
    if (!next) return;
    onChange(next.id);
    buttonRefs.current[nextIndex]?.focus();
  };

  return (
    <div
      role="tablist"
      aria-label={label}
      className="inline-flex flex-wrap gap-1 rounded-xl border border-border bg-card p-1"
    >
      {options.map((option, index) => {
        const selected = option.id === activeId;
        return (
          <button
            key={option.id}
            ref={(element) => {
              buttonRefs.current[index] = element;
            }}
            id={`${idPrefix}-tab-${option.id}`}
            type="button"
            role="tab"
            aria-selected={selected}
            aria-controls={`${idPrefix}-panel-${option.id}`}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(option.id)}
            onKeyDown={(event) => handleKeyDown(event, index)}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
              selected
                ? 'bg-primary/10 text-primary'
                : 'text-muted hover:bg-surface hover:text-fg'
            }`}
          >
            {option.label}
            {typeof option.count === 'number' && (
              <span
                className={`rounded-full px-1.5 py-0.5 text-[11px] tabular-nums ${
                  selected ? 'bg-primary/15 text-primary' : 'bg-surface text-muted'
                }`}
              >
                {option.count}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
