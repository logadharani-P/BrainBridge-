import {
  Award,
  CalendarCheck,
  ClipboardCheck,
  Flame,
  Layers,
  Star,
  Target,
  Trophy,
  type LucideIcon,
} from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import type { AchievementOut } from '@/types/api';
import { formatDateTime } from '@/utils/resources';

const ACHIEVEMENT_ICONS: Record<string, LucideIcon> = {
  'clipboard-check': ClipboardCheck,
  star: Star,
  layers: Layers,
  trophy: Trophy,
  flame: Flame,
  'calendar-check': CalendarCheck,
  target: Target,
};

function formatProgressValue(value: number): string {
  if (Number.isInteger(value)) return String(value);
  return String(Math.round(value * 100) / 100);
}

export function AchievementCard({ achievement }: { achievement: AchievementOut }) {
  const Icon = ACHIEVEMENT_ICONS[achievement.icon] ?? Award;
  const earned = achievement.earned;
  const percent = Math.max(0, Math.min(100, achievement.progress_percent));

  return (
    <article
      className={`flex h-full flex-col rounded-xl border p-4 ${
        earned
          ? 'border-success/40 bg-success/5'
          : 'border-dashed border-border bg-card'
      }`}
      aria-label={`${achievement.name}: ${earned ? 'earned' : 'locked'}`}
    >
      <div className="flex items-start justify-between gap-3">
        <span
          className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${
            earned ? 'bg-success/15 text-success' : 'bg-surface text-muted'
          }`}
        >
          <Icon className="h-5 w-5" aria-hidden="true" />
        </span>
        <Badge tone={earned ? 'success' : 'neutral'}>
          {earned ? 'Earned' : 'Locked'}
        </Badge>
      </div>

      <h3 className="mt-3 text-sm font-semibold text-fg">{achievement.name}</h3>
      <p className="mt-1 text-xs leading-relaxed text-muted">
        {achievement.description}
      </p>

      <div className="flex-1" />
      {earned ? (
        <p className="mt-3 text-xs font-medium text-success">
          {achievement.unlocked_at
            ? `Unlocked ${formatDateTime(achievement.unlocked_at)}`
            : 'Unlocked from verified activity'}
        </p>
      ) : (
        <div className="mt-3">
          <div className="mb-1 flex items-center justify-between gap-2 text-[11px] text-muted">
            <span>Progress</span>
            <span className="font-medium text-fg">
              {formatProgressValue(achievement.progress_current)} /{' '}
              {formatProgressValue(achievement.progress_target)}
            </span>
          </div>
          <div
            className="h-1.5 overflow-hidden rounded-full bg-surface"
            role="progressbar"
            aria-label={`${achievement.name} progress`}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={percent}
          >
            <div
              className="h-full rounded-full bg-primary"
              style={{ width: `${percent}%` }}
            />
          </div>
        </div>
      )}
    </article>
  );
}
