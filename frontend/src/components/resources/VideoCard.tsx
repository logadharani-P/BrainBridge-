import { ExternalLink, PlayCircle, Sparkles } from 'lucide-react';

import { Badge } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { ResourceImage } from '@/components/resources/ResourceImage';
import { ResourceSaveButton } from '@/components/resources/ResourceSaveButton';
import type { SavedVideo, VideoOut } from '@/types/api';
import {
  formatDuration,
  formatPublishedDate,
  safeHttpUrl,
} from '@/utils/resources';

interface VideoCardProps {
  video: VideoOut;
  saved?: SavedVideo;
  onOpen: (video: VideoOut) => void;
  recommendationReason?: string;
  previouslyViewed?: boolean;
}

export function VideoCard({
  video,
  saved,
  onOpen,
  recommendationReason,
  previouslyViewed = false,
}: VideoCardProps) {
  const duration = formatDuration(video.duration_seconds);
  const published = formatPublishedDate(video.published_at);
  const youtubeUrl =
    video.provider === 'youtube' && video.provider_id
      ? safeHttpUrl(video.video_url)
      : null;
  const attribution = video.attribution.trim() || null;
  const channel = video.channel_title?.trim() || 'Channel not listed by the source';

  return (
    <li className="h-full">
      <article className="surface-card flex h-full flex-col overflow-hidden">
        <div className="relative aspect-video w-full overflow-hidden bg-surface">
          <ResourceImage
            kind="video"
            src={video.thumbnail_url}
            title={video.title}
            className="h-full w-full object-cover"
          />
          {duration && (
            <span className="absolute bottom-2 right-2 rounded-md bg-slate-950/85 px-2 py-0.5 text-xs font-medium tabular-nums text-white">
              {duration}
            </span>
          )}
        </div>

        <div className="flex flex-1 flex-col p-4 sm:p-5">
          <h3 className="text-sm font-semibold leading-snug text-fg sm:text-base">
            <button
              type="button"
              onClick={() => onOpen(video)}
              className="break-words text-left transition-colors hover:text-primary hover:underline"
              aria-label={`View video details: ${video.title}`}
            >
              {video.title}
            </button>
          </h3>
          <p className="mt-1 text-xs text-muted sm:text-sm">{channel}</p>
          <p className="mt-1 text-xs text-muted">
            {published ? `Published ${published}` : 'Publication date not listed by the source'}
          </p>

          {video.description && (
            <p className="mt-2.5 line-clamp-3 text-sm leading-relaxed text-muted">
              {video.description}
            </p>
          )}

          {recommendationReason && (
            <div className="mt-3 rounded-xl border border-primary/20 bg-primary/5 p-3">
              <p className="flex items-center gap-1.5 text-xs font-semibold text-primary">
                <Sparkles className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                Why this is recommended
              </p>
              <p className="mt-1 text-xs leading-relaxed text-fg">{recommendationReason}</p>
              {previouslyViewed && (
                <Badge tone="warning">
                  <span className="ml-0.5">Viewed before</span>
                </Badge>
              )}
            </div>
          )}
        </div>

        <footer className="mt-auto flex flex-col gap-2 border-t border-border px-4 py-3 sm:flex-row sm:items-center sm:justify-between sm:px-5">
          <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
            {attribution && <span>{attribution}</span>}
            {youtubeUrl && (
              <a
                href={youtubeUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 font-medium text-primary hover:underline"
                aria-label={`Open ${video.title} on YouTube`}
              >
                <PlayCircle className="h-3.5 w-3.5" aria-hidden="true" />
                Open on YouTube
                <ExternalLink className="h-3 w-3" aria-hidden="true" />
              </a>
            )}
          </div>
          <div className="flex shrink-0 items-center gap-1.5">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => onOpen(video)}
              aria-label={`View details for ${video.title}`}
            >
              Details
            </Button>
            <ResourceSaveButton
              resourceType="video"
              provider={video.provider}
              providerId={video.provider_id}
              title={video.title}
              savedId={saved?.id}
            />
          </div>
        </footer>
      </article>
    </li>
  );
}
