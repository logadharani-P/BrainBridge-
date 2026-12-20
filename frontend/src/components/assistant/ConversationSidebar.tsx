import { useState } from 'react';
import { Check, MessageSquareText, Pencil, Plus, Trash2, X } from 'lucide-react';

import { Button } from '@/components/common/Button';
import type { Conversation } from '@/types/api';

interface ConversationSidebarProps {
  conversations: Conversation[];
  isLoading: boolean;
  isError: boolean;
  errorMessage: string;
  onRetry: () => void;
  selectedId: string | null;
  onSelect: (id: string) => void;
  onNewChat: () => void;
  onRename: (id: string, title: string) => void;
  onDelete: (id: string) => void;
  busy: boolean;
  onCloseMobile?: () => void;
}

function conversationMeta(conversation: Conversation): string {
  const count =
    conversation.message_count === 0
      ? 'No messages'
      : `${conversation.message_count} message${conversation.message_count === 1 ? '' : 's'}`;
  return `${count} · ${conversation.language === 'ta' ? 'Tamil' : 'English'}`;
}

export function ConversationSidebar({
  conversations,
  isLoading,
  isError,
  errorMessage,
  onRetry,
  selectedId,
  onSelect,
  onNewChat,
  onRename,
  onDelete,
  busy,
  onCloseMobile,
}: ConversationSidebarProps) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState('');
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const startRename = (conversation: Conversation) => {
    setConfirmDeleteId(null);
    setEditingId(conversation.id);
    setEditTitle(conversation.title);
  };

  const submitRename = (conversation: Conversation) => {
    const title = editTitle.trim();
    if (!title) return;
    if (title !== conversation.title) onRename(conversation.id, title);
    setEditingId(null);
  };

  return (
    <div className="flex h-full min-h-0 flex-col bg-card">
      <div className="flex items-center justify-between gap-2 border-b border-border px-4 py-3">
        <h2 className="text-sm font-semibold text-fg">Conversations</h2>
        {onCloseMobile && (
          <button
            type="button"
            onClick={onCloseMobile}
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-muted transition-colors hover:bg-surface hover:text-fg"
            aria-label="Close conversation history"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        )}
      </div>

      <div className="p-3">
        <Button
          fullWidth
          size="sm"
          leftIcon={<Plus className="h-4 w-4" aria-hidden="true" />}
          onClick={onNewChat}
          disabled={busy}
        >
          New chat
        </Button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-3">
        {isLoading ? (
          <div className="space-y-2 px-1 py-1" aria-busy="true" aria-label="Loading conversations">
            {[0, 1, 2].map((item) => (
              <div key={item} className="animate-pulse rounded-xl border border-border p-3">
                <div className="h-3 w-3/4 rounded bg-surface" />
                <div className="mt-2 h-2.5 w-1/2 rounded bg-surface" />
              </div>
            ))}
          </div>
        ) : isError ? (
          <div
            role="alert"
            className="rounded-xl border border-error/30 bg-error/5 p-3 text-xs text-muted"
          >
            <p className="font-medium text-fg">Couldn&apos;t load conversations</p>
            <p className="mt-1 break-words">{errorMessage}</p>
            <button
              type="button"
              onClick={onRetry}
              className="mt-2 font-medium text-primary hover:underline"
            >
              Retry
            </button>
          </div>
        ) : conversations.length === 0 ? (
          <div className="px-3 py-8 text-center">
            <MessageSquareText className="mx-auto h-6 w-6 text-muted" aria-hidden="true" />
            <p className="mt-2 text-sm font-medium text-fg">No conversations yet</p>
            <p className="mt-1 text-xs leading-relaxed text-muted">
              Start a new chat and your saved conversations will appear here.
            </p>
          </div>
        ) : (
          <ul className="space-y-1" aria-label="Saved conversations">
            {conversations.map((conversation) => {
              const active = conversation.id === selectedId;
              const editing = editingId === conversation.id;
              return (
                <li
                  key={conversation.id}
                  className={[
                    'rounded-xl border p-1 transition-colors',
                    active
                      ? 'border-primary/30 bg-primary/10'
                      : 'border-transparent hover:bg-surface',
                  ].join(' ')}
                >
                  {editing ? (
                    <form
                      className="flex items-center gap-1 px-1 py-1"
                      onSubmit={(event) => {
                        event.preventDefault();
                        submitRename(conversation);
                      }}
                    >
                      <input
                        autoFocus
                        aria-label="Conversation title"
                        value={editTitle}
                        onChange={(event) => setEditTitle(event.target.value)}
                        onKeyDown={(event) => {
                          if (event.key === 'Escape') setEditingId(null);
                        }}
                        maxLength={120}
                        className="min-w-0 flex-1 rounded-lg border border-border bg-card px-2 py-1.5 text-sm text-fg focus:border-primary"
                      />
                      <button
                        type="submit"
                        aria-label="Save title"
                        disabled={busy || !editTitle.trim()}
                        className="rounded-lg p-1.5 text-primary hover:bg-surface disabled:opacity-40"
                      >
                        <Check className="h-4 w-4" aria-hidden="true" />
                      </button>
                      <button
                        type="button"
                        aria-label="Cancel rename"
                        onClick={() => setEditingId(null)}
                        className="rounded-lg p-1.5 text-muted hover:bg-surface hover:text-fg"
                      >
                        <X className="h-4 w-4" aria-hidden="true" />
                      </button>
                    </form>
                  ) : (
                    <div className="flex items-start gap-1">
                      <button
                        type="button"
                        onClick={() => onSelect(conversation.id)}
                        disabled={busy}
                        aria-current={active ? 'true' : undefined}
                        className="flex min-w-0 flex-1 flex-col rounded-lg px-2 py-1.5 text-left disabled:cursor-not-allowed disabled:opacity-60"
                      >
                        <span className="truncate text-sm font-medium text-fg">
                          {conversation.title}
                        </span>
                        <span className="mt-0.5 truncate text-[11px] text-muted">
                          {conversationMeta(conversation)}
                        </span>
                      </button>
                      <div className="flex shrink-0 items-center gap-0.5 pt-0.5">
                        <button
                          type="button"
                          onClick={() => startRename(conversation)}
                          disabled={busy}
                          aria-label={`Rename conversation: ${conversation.title}`}
                          title="Rename"
                          className="rounded-lg p-1.5 text-muted transition-colors hover:bg-card hover:text-fg disabled:opacity-40"
                        >
                          <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setEditingId(null);
                            setConfirmDeleteId(conversation.id);
                          }}
                          disabled={busy}
                          aria-label={`Delete conversation: ${conversation.title}`}
                          title="Delete"
                          className="rounded-lg p-1.5 text-muted transition-colors hover:bg-card hover:text-error disabled:opacity-40"
                        >
                          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                        </button>
                      </div>
                    </div>
                  )}

                  {confirmDeleteId === conversation.id && (
                    <div className="mt-1 rounded-lg border border-error/30 bg-error/5 p-2.5">
                      <p className="text-xs text-fg">
                        Delete this conversation and all its messages?
                      </p>
                      <div className="mt-2 flex items-center gap-2">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => {
                            setConfirmDeleteId(null);
                            onDelete(conversation.id);
                          }}
                          className="rounded-lg bg-error px-2.5 py-1 text-xs font-medium text-white transition-colors hover:bg-error/90 disabled:opacity-50"
                        >
                          Delete
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteId(null)}
                          className="rounded-lg border border-border bg-card px-2.5 py-1 text-xs font-medium text-fg transition-colors hover:bg-surface"
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </div>
  );
}
