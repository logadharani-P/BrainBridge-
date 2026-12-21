import { Link } from 'react-router-dom';
import { ArrowRight, Lightbulb } from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import type { RecommendationOut } from '@/types/api';
import {
  PLAN_PRIORITY_LABELS,
  PLAN_PRIORITY_TONES,
  RECOMMENDATION_KIND_LABELS,
} from '@/utils/learning';

interface RecommendationCardProps {
  recommendation: RecommendationOut;
  compact?: boolean;
}

export function RecommendationCard({
  recommendation,
  compact = false,
}: RecommendationCardProps) {
  return (
    <article
      className="flex h-full flex-col rounded-xl border border-border p-4"
      aria-label={recommendation.title}
    >
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone="primary">
          {RECOMMENDATION_KIND_LABELS[recommendation.kind]}
        </Badge>
        <Badge tone={PLAN_PRIORITY_TONES[recommendation.priority]}>
          {PLAN_PRIORITY_LABELS[recommendation.priority]}
        </Badge>
        {recommendation.topic && <Badge tone="neutral">{recommendation.topic}</Badge>}
      </div>

      <h3 className="mt-2.5 flex items-start gap-2 text-sm font-semibold leading-relaxed text-fg">
        <Lightbulb
          className="mt-0.5 h-4 w-4 shrink-0 text-primary"
          aria-hidden="true"
        />
        <span>{recommendation.title}</span>
      </h3>

      <p className="mt-2 text-sm leading-relaxed text-fg">{recommendation.what}</p>
      <p className="mt-1.5 text-xs leading-relaxed text-muted">{recommendation.why}</p>

      {recommendation.evidence.length > 0 && (
        <ul
          className="mt-3 flex flex-wrap gap-1.5"
          aria-label={`Signals for ${recommendation.title}`}
        >
          {recommendation.evidence.map((item, index) => (
            <li
              key={`${item.label}-${index}`}
              className="rounded-lg border border-border bg-surface/60 px-2 py-1 text-[11px] leading-snug text-muted"
            >
              <span className="font-medium text-fg">{item.label}:</span> {item.value}
            </li>
          ))}
        </ul>
      )}

      {!compact && (
        <div className="mt-4 flex-1" />
      )}
      <Link
        to={recommendation.action_route}
        className={`inline-flex items-center gap-1.5 text-sm font-medium text-primary hover:underline ${
          compact ? 'mt-3' : 'mt-4'
        }`}
        aria-label={`${recommendation.action_label}: ${recommendation.title}`}
      >
        {recommendation.action_label}
        <ArrowRight className="h-4 w-4" aria-hidden="true" />
      </Link>
    </article>
  );
}
