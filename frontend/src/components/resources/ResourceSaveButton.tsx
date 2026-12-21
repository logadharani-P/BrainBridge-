import { useEffect, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Bookmark, BookmarkCheck } from 'lucide-react';

import { Button } from '@/components/common/Button';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { ApiError, api } from '@/services/api';
import type { BookProvider, ResourceType } from '@/types/api';
import { resourceErrorMessage } from '@/utils/resources';

interface ResourceSaveButtonProps {
  resourceType: ResourceType;
  provider: string;
  providerId: string;
  title: string;
  savedId?: string;
  size?: 'sm' | 'md';
}

/**
 * Backend-persisted save/unsave control. State comes from the saved resources
 * API; the local override only bridges the gap until the saved list refetches.
 */
export function ResourceSaveButton({
  resourceType,
  provider,
  providerId,
  title,
  savedId,
  size = 'sm',
}: ResourceSaveButtonProps) {
  const { session, userId } = useAuth();
  const token = session?.access_token ?? null;
  const queryClient = useQueryClient();
  const toast = useToast();
  const [override, setOverride] = useState<string | null | undefined>(undefined);

  useEffect(() => {
    setOverride(undefined);
  }, [savedId]);

  const effectiveSavedId = override !== undefined ? override : (savedId ?? null);

  const invalidateLibrary = () => {
    if (!userId) return;
    void queryClient.invalidateQueries({ queryKey: ['resources', userId, 'saved'] });
    void queryClient.invalidateQueries({
      queryKey: ['resources', userId, 'recommendations'],
    });
    void queryClient.invalidateQueries({ queryKey: ['resources', userId, 'history'] });
  };

  const saveMutation = useMutation({
    mutationFn: async () => {
      if (resourceType === 'book') {
        const saved = await api.saveBook(token as string, {
          provider: provider as BookProvider,
          provider_id: providerId,
        });
        return saved.id;
      }
      const saved = await api.saveVideo(token as string, providerId);
      return saved.id;
    },
    onSuccess: (savedId) => {
      setOverride(savedId);
      toast.success(
        resourceType === 'book' ? 'Book saved' : 'Video saved',
        `“${title}” was added to your saved library.`,
      );
      invalidateLibrary();
    },
    onError: (error) => {
      if (error instanceof ApiError && error.code === 'resource_already_saved') {
        invalidateLibrary();
      }
      toast.error(
        resourceType === 'book' ? 'Could not save book' : 'Could not save video',
        resourceErrorMessage(error),
      );
    },
  });

  const unsaveMutation = useMutation({
    mutationFn: () => {
      if (!effectiveSavedId) return Promise.reject(new Error('No saved resource ID.'));
      if (resourceType === 'book') {
        return api.unsaveBook(token as string, effectiveSavedId);
      }
      return api.unsaveVideo(token as string, effectiveSavedId);
    },
    onSuccess: () => {
      setOverride(null);
      toast.success(
        'Removed from saved library',
        `“${title}” is no longer in your saved resources.`,
      );
      invalidateLibrary();
    },
    onError: (error) => {
      toast.error(
        resourceType === 'book' ? 'Could not remove book' : 'Could not remove video',
        resourceErrorMessage(error),
      );
    },
  });

  const pending = saveMutation.isPending || unsaveMutation.isPending;
  const isSaved = Boolean(effectiveSavedId);
  const label = isSaved ? 'Saved' : 'Save';

  return (
    <Button
      type="button"
      variant={isSaved ? 'secondary' : 'primary'}
      size={size}
      loading={pending}
      disabled={!token || pending}
      aria-pressed={isSaved}
      aria-label={isSaved ? `Remove ${title} from saved` : `Save ${title}`}
      onClick={() => {
        if (pending) return;
        if (isSaved) {
          unsaveMutation.mutate();
        } else {
          saveMutation.mutate();
        }
      }}
      leftIcon={
        !pending ? (
          isSaved ? (
            <BookmarkCheck className="h-3.5 w-3.5" aria-hidden="true" />
          ) : (
            <Bookmark className="h-3.5 w-3.5" aria-hidden="true" />
          )
        ) : undefined
      }
    >
      {label}
    </Button>
  );
}
