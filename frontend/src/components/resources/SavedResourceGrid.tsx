import { BookCard } from '@/components/resources/BookCard';
import { VideoCard } from '@/components/resources/VideoCard';
import type { BookOut, SavedResource, VideoOut } from '@/types/api';

interface SavedResourceGridProps {
  items: readonly SavedResource[];
  onOpenBook: (book: BookOut) => void;
  onOpenVideo: (video: VideoOut) => void;
}

export function SavedResourceGrid({
  items,
  onOpenBook,
  onOpenVideo,
}: SavedResourceGridProps) {
  return (
    <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
      {items.map((item) =>
        item.resource_type === 'book' ? (
          <BookCard
            key={item.id}
            book={item}
            saved={item}
            onOpen={onOpenBook}
          />
        ) : (
          <VideoCard
            key={item.id}
            video={item}
            saved={item}
            onOpen={onOpenVideo}
          />
        ),
      )}
    </ul>
  );
}
