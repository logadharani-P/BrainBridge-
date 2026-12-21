import { useEffect, useState } from 'react';
import { BookOpen, PlayCircle } from 'lucide-react';

import { safeHttpUrl } from '@/utils/resources';

interface ResourceImageProps {
  kind: 'book' | 'video';
  src: string | null | undefined;
  title: string;
  className?: string;
}

/**
 * Renders a provider-supplied cover/thumbnail or an honest fallback. Broken or
 * missing provider images never show a browser broken-image icon.
 */
export function ResourceImage({ kind, src, title, className = '' }: ResourceImageProps) {
  const [failed, setFailed] = useState(false);
  const url = safeHttpUrl(src);

  useEffect(() => {
    setFailed(false);
  }, [src]);

  if (!url || failed) {
    const Icon = kind === 'book' ? BookOpen : PlayCircle;
    const label = kind === 'book' ? 'No cover available' : 'Thumbnail unavailable';
    return (
      <div
        role="img"
        aria-label={`${label} for ${title}`}
        className={`flex h-full w-full flex-col items-center justify-center gap-1.5 bg-surface text-muted ${className}`}
      >
        <Icon className="h-8 w-8 text-primary/70" aria-hidden="true" />
        <span className="px-2 text-center text-[11px] font-medium">{label}</span>
      </div>
    );
  }

  return (
    <img
      src={url}
      alt={kind === 'book' ? `Cover of ${title}` : `Thumbnail for ${title}`}
      loading="lazy"
      referrerPolicy="no-referrer"
      onError={() => setFailed(true)}
      className={className}
    />
  );
}
