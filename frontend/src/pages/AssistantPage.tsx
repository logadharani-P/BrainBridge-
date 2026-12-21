import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { AlertCircle, History, RefreshCw, Send, Sparkles } from 'lucide-react';
import { useNavigate } from 'react-router-dom';

import { ConversationSidebar } from '@/components/assistant/ConversationSidebar';
import { DocumentPicker } from '@/components/assistant/DocumentPicker';
import { MessageBubble, TypingIndicator } from '@/components/assistant/MessageBubble';
import { Button } from '@/components/common/Button';
import { ErrorState } from '@/components/common/ErrorState';
import { Spinner } from '@/components/common/Spinner';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { useFocusTrap } from '@/hooks/useFocusTrap';
import {
  conversationQueryKey,
  conversationsQueryKey,
  useAIStatus,
  useConversation,
  useConversations,
} from '@/hooks/useAssistant';
import { useProfile } from '@/hooks/useProfile';
import { ApiError, api } from '@/services/api';
import type {
  Citation,
  Conversation,
  ConversationDetail,
  Language,
} from '@/types/api';

const MAX_MESSAGE_LENGTH = 4000;

const STARTER_PROMPTS = [
  'Explain recursion with a simple example.',
  'What is the difference between a list and a tuple in Python?',
  'Help me understand Ohm\u2019s law step by step.',
];

function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return 'Something went wrong. Please try again.';
}

function sameDocumentSelection(left: string[], right: string[]): boolean {
  if (left.length !== right.length) return false;
  const sortedLeft = [...left].sort();
  const sortedRight = [...right].sort();
  return sortedLeft.every((value, index) => value === sortedRight[index]);
}

interface PendingSend {
  content: string;
}

interface SendFailure {
  content: string;
  message: string;
}

export function AssistantPage() {
  const { session, userId } = useAuth();
  const token = session?.access_token ?? null;
  const queryClient = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();
  const { data: profile } = useProfile();

  const conversationsQuery = useConversations();
  const aiStatusQuery = useAIStatus();

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [newChatLanguage, setNewChatLanguage] = useState<Language | null>(null);
  const [input, setInput] = useState('');
  const [inputError, setInputError] = useState<string | null>(null);
  const [pending, setPending] = useState<PendingSend | null>(null);
  const [sendFailure, setSendFailure] = useState<SendFailure | null>(null);
  const [selectedDocumentIds, setSelectedDocumentIds] = useState<string[]>([]);
  const [documentsOpen, setDocumentsOpen] = useState(false);

  const detailQuery = useConversation(selectedId);

  const inputRef = useRef<HTMLTextAreaElement | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);
  const sendingRef = useRef(false);
  const selectedIdRef = useRef<string | null>(null);
  const activeDocIdsRef = useRef<string[]>([]);
  const mobileDrawerRef = useRef<HTMLDivElement | null>(null);
  const reduceMotion = useReducedMotion();

  useEffect(() => {
    selectedIdRef.current = selectedId;
  }, [selectedId]);

  useFocusTrap(sidebarOpen, mobileDrawerRef, {
    onEscape: () => setSidebarOpen(false),
  });

  // ---------------------------------------------------------------------
  // Mutations for sidebar actions and language changes
  // ---------------------------------------------------------------------

  const renameMutation = useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) =>
      api.updateConversation(token as string, id, { title }),
    onSuccess: (updated) => {
      if (!userId) return;
      queryClient.setQueryData<Conversation[]>(conversationsQueryKey(userId), (old) =>
        old ? old.map((item) => (item.id === updated.id ? updated : item)) : old,
      );
      queryClient.setQueryData<ConversationDetail>(
        conversationQueryKey(userId, updated.id),
        (old) => (old ? { ...old, ...updated, messages: old.messages } : old),
      );
      toast.success('Conversation renamed');
    },
    onError: (error) => {
      toast.error('Could not rename conversation', errorMessage(error));
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.deleteConversation(token as string, id),
    onSuccess: (_, id) => {
      if (!userId) return;
      queryClient.setQueryData<Conversation[]>(conversationsQueryKey(userId), (old) =>
        old ? old.filter((item) => item.id !== id) : old,
      );
      queryClient.removeQueries({ queryKey: conversationQueryKey(userId, id) });
      if (selectedIdRef.current === id) {
        setSelectedId(null);
        setSendFailure(null);
        setInput('');
        setInputError(null);
      }
      toast.success('Conversation deleted');
    },
    onError: (error) => {
      toast.error('Could not delete conversation', errorMessage(error));
    },
  });

  const languageMutation = useMutation({
    mutationFn: ({ id, language }: { id: string; language: Language }) =>
      api.updateConversation(token as string, id, { language }),
    onSuccess: (updated) => {
      if (!userId) return;
      queryClient.setQueryData<Conversation[]>(conversationsQueryKey(userId), (old) =>
        old ? old.map((item) => (item.id === updated.id ? updated : item)) : old,
      );
      queryClient.setQueryData<ConversationDetail>(
        conversationQueryKey(userId, updated.id),
        (old) => (old ? { ...old, ...updated, messages: old.messages } : old),
      );
      toast.success('Response language updated');
    },
    onError: (error) => {
      toast.error('Could not change response language', errorMessage(error));
    },
  });

  // ---------------------------------------------------------------------
  // Derived state
  // ---------------------------------------------------------------------

  const conversations = useMemo(
    () => conversationsQuery.data ?? [],
    [conversationsQuery.data],
  );
  const selectedListItem = selectedId
    ? conversations.find((item) => item.id === selectedId) ?? null
    : null;
  const activeConversation = selectedId
    ? detailQuery.data ?? selectedListItem
    : null;
  const draftLanguage: Language = newChatLanguage ?? profile?.preferred_language ?? 'en';
  const activeLanguage: Language = activeConversation?.language ?? draftLanguage;
  const activeDocumentIdsSignature = (activeConversation?.active_document_ids ?? []).join('|');

  // Keep the composer's grounding selection in sync with the opened conversation.
  // The signature only changes when the server's stored selection changes, so a
  // user's in-progress selection is not overwritten before they send.
  useEffect(() => {
    if (!selectedId) return;
    const ids = activeConversation?.active_document_ids ?? [];
    activeDocIdsRef.current = ids;
    setSelectedDocumentIds(ids);
  }, [selectedId, activeDocumentIdsSignature]);

  const messages = useMemo(
    () => detailQuery.data?.messages ?? [],
    [detailQuery.data?.messages],
  );
  const sortedMessages = useMemo(
    () => [...messages].sort((a, b) => a.position - b.position),
    [messages],
  );

  const isSending = pending !== null;
  const aiUnavailable = aiStatusQuery.data?.configured === false;
  const selectedDetailLoading = Boolean(selectedId) && detailQuery.isLoading;
  const selectedDetailError =
    Boolean(selectedId) && detailQuery.isError && !detailQuery.data;
  const composerDisabled =
    isSending ||
    aiUnavailable ||
    selectedDetailLoading ||
    selectedDetailError ||
    languageMutation.isPending;

  // Keep the newest message / typing indicator in view.
  useEffect(() => {
    const node = endRef.current;
    if (node && typeof node.scrollIntoView === 'function') {
      node.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  }, [selectedId, sortedMessages.length, pending, sendFailure]);

  // ---------------------------------------------------------------------
  // Handlers
  // ---------------------------------------------------------------------

  const handleSelectConversation = useCallback((id: string) => {
    if (sendingRef.current) return;
    setSelectedId(id);
    setSendFailure(null);
    setInput('');
    setInputError(null);
    setDocumentsOpen(false);
    setSidebarOpen(false);
  }, []);

  const handleNewChat = useCallback(() => {
    if (sendingRef.current) return;
    setSelectedId(null);
    setSendFailure(null);
    setInput('');
    setInputError(null);
    setDocumentsOpen(false);
    setSelectedDocumentIds([]);
    activeDocIdsRef.current = [];
    setSidebarOpen(false);
    window.setTimeout(() => inputRef.current?.focus(), 0);
  }, []);

  const handleLanguageChange = (language: Language) => {
    if (isSending || languageMutation.isPending) return;
    if (!selectedId) {
      setNewChatLanguage(language);
      return;
    }
    languageMutation.mutate({ id: selectedId, language });
  };

  const deliver = async (rawContent: string) => {
    const content = rawContent.trim();
    if (!content || sendingRef.current || !token || !userId) return;
    if (content.length > MAX_MESSAGE_LENGTH) {
      setInputError(`Messages can be at most ${MAX_MESSAGE_LENGTH} characters.`);
      return;
    }

    sendingRef.current = true;
    setInputError(null);
    setSendFailure(null);
    setPending({ content });
    setInput('');

    const chosenDocumentIds = selectedDocumentIds;
    const previousActiveIds = activeDocIdsRef.current;
    const hadConversation = Boolean(selectedId);
    const selectionUnchanged =
      hadConversation && sameDocumentSelection(chosenDocumentIds, previousActiveIds);
    const documentIdsArg =
      selectionUnchanged || (!hadConversation && chosenDocumentIds.length === 0)
        ? undefined
        : chosenDocumentIds;

    let targetId = selectedId;
    try {
      if (!targetId) {
        const created = await api.createConversation(token, { language: draftLanguage });
        targetId = created.id;
        queryClient.setQueryData<Conversation[]>(conversationsQueryKey(userId), (old) => [
          created,
          ...(old ?? []).filter((item) => item.id !== created.id),
        ]);
        queryClient.setQueryData<ConversationDetail>(
          conversationQueryKey(userId, created.id),
          { ...created, messages: [] },
        );
        setSelectedId(targetId);
      }

      const result =
        documentIdsArg === undefined
          ? await api.sendMessage(token, targetId, content)
          : await api.sendMessage(token, targetId, content, documentIdsArg);

      // Cache is updated only with the server-confirmed persisted messages.
      queryClient.setQueryData<ConversationDetail>(
        conversationQueryKey(userId, targetId),
        (old) => {
          const existing = old?.messages ?? [];
          const existingIds = new Set(existing.map((message) => message.id));
          const additions = [result.user_message, result.assistant_message].filter(
            (message) => !existingIds.has(message.id),
          );
          return {
            ...(old ?? { ...result.conversation, messages: [] }),
            ...result.conversation,
            messages: [...existing, ...additions],
          };
        },
      );
      queryClient.setQueryData<Conversation[]>(conversationsQueryKey(userId), (old) => [
        result.conversation,
        ...(old ?? []).filter((item) => item.id !== result.conversation.id),
      ]);
      const appliedIds = result.conversation.active_document_ids ?? chosenDocumentIds;
      activeDocIdsRef.current = appliedIds;
      setSelectedDocumentIds(appliedIds);
      setPending(null);
    } catch (error) {
      // The backend stores nothing when the AI call fails, so surface the error
      // with an explicit retry instead of showing a fabricated reply. Restore the
      // selection the user made in case creating the conversation reset it.
      setSelectedDocumentIds(chosenDocumentIds);
      setPending(null);
      setSendFailure({ content, message: errorMessage(error) });
    } finally {
      sendingRef.current = false;
    }
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (composerDisabled) return;
    void deliver(input);
  };

  const handleInputKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      if (!composerDisabled && input.trim()) {
        void deliver(input);
      }
    }
  };

  const applyStarterPrompt = (prompt: string) => {
    setInput(prompt);
    setInputError(null);
    inputRef.current?.focus();
  };

  const handleOpenSource = useCallback(
    (citation: Citation) => {
      navigate('/materials', { state: { documentId: citation.document_id } });
    },
    [navigate],
  );

  const sidebarProps = {
    conversations,
    isLoading: conversationsQuery.isLoading,
    isError: conversationsQuery.isError,
    errorMessage: conversationsQuery.isError ? errorMessage(conversationsQuery.error) : '',
    onRetry: () => void conversationsQuery.refetch(),
    selectedId,
    onSelect: handleSelectConversation,
    onNewChat: handleNewChat,
    onRename: (id: string, title: string) => renameMutation.mutate({ id, title }),
    onDelete: (id: string) => deleteMutation.mutate(id),
    busy: isSending || renameMutation.isPending || deleteMutation.isPending,
  };

  const showEmptyChat = sortedMessages.length === 0 && !pending && !sendFailure;

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3">
        <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-primary/10 text-primary">
          <Sparkles className="h-5 w-5" aria-hidden="true" />
        </span>
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-primary">
            AI Assistant
          </p>
          <p className="text-sm text-muted">
            Step-by-step explanations in English or Tamil, saved to your account.
          </p>
        </div>
      </div>

      <div className="surface-card flex h-[calc(100dvh-11.5rem)] min-h-[540px] overflow-hidden p-0">
        {/* Desktop conversation sidebar */}
        <aside className="hidden w-72 shrink-0 border-r border-border bg-surface/30 md:block">
          <ConversationSidebar {...sidebarProps} />
        </aside>

        {/* Mobile conversation drawer */}
        <AnimatePresence>
          {sidebarOpen && (
            <div className="fixed inset-0 z-50 md:hidden">
              <motion.div
                className="absolute inset-0 bg-slate-950/40"
                initial={reduceMotion ? false : { opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={reduceMotion ? undefined : { opacity: 0 }}
                transition={{ duration: reduceMotion ? 0 : 0.15 }}
                onClick={() => setSidebarOpen(false)}
                aria-hidden="true"
              />
              <motion.div
                ref={mobileDrawerRef}
                role="dialog"
                aria-modal="true"
                aria-label="Conversation history"
                tabIndex={-1}
                className="absolute inset-y-0 left-0 flex w-80 max-w-[86vw] flex-col bg-card shadow-raised outline-none"
                initial={reduceMotion ? false : { x: '-100%' }}
                animate={{ x: 0 }}
                exit={reduceMotion ? undefined : { x: '-100%' }}
                transition={{ duration: reduceMotion ? 0 : 0.2, ease: 'easeOut' }}
              >
                <ConversationSidebar
                  {...sidebarProps}
                  onCloseMobile={() => setSidebarOpen(false)}
                />
              </motion.div>
            </div>
          )}
        </AnimatePresence>

        {/* Chat pane */}
        <section className="flex min-w-0 flex-1 flex-col" aria-label="AI assistant chat">
          <header className="flex items-center justify-between gap-3 border-b border-border px-4 py-3 sm:px-5">
            <div className="flex min-w-0 items-center gap-2.5">
              <button
                type="button"
                onClick={() => setSidebarOpen(true)}
                className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-border bg-card text-fg transition-colors hover:bg-surface md:hidden"
                aria-label="Open conversation history"
              >
                <History className="h-4 w-4" aria-hidden="true" />
              </button>
              <div className="min-w-0">
                <h1 className="truncate text-base font-semibold text-fg">
                  {activeConversation?.title ?? 'New conversation'}
                </h1>
                <p className="truncate text-xs text-muted">
                  {activeConversation
                    ? activeConversation.message_count === 0
                      ? 'No messages yet'
                      : `${activeConversation.message_count} message${
                          activeConversation.message_count === 1 ? '' : 's'
                        }`
                    : 'Ask a question to get started'}
                </p>
              </div>
            </div>

            <label className="flex shrink-0 items-center gap-2 text-xs font-medium text-muted">
              <span className="hidden sm:inline">Language</span>
              <select
                aria-label="Response language"
                value={activeLanguage}
                onChange={(event) => handleLanguageChange(event.target.value as Language)}
                disabled={isSending || languageMutation.isPending}
                className="rounded-lg border border-border bg-card px-2.5 py-1.5 text-xs font-medium text-fg focus:border-primary disabled:cursor-not-allowed disabled:opacity-60"
              >
                <option value="en">English</option>
                <option value="ta">தமிழ் (Tamil)</option>
              </select>
            </label>
          </header>

          {aiUnavailable && (
            <div
              role="status"
              className="mx-4 mt-4 flex items-start gap-3 rounded-xl border border-warning/40 bg-warning/10 px-4 py-3 text-sm sm:mx-6"
            >
              <AlertCircle
                className="mt-0.5 h-4 w-4 shrink-0 text-warning"
                aria-hidden="true"
              />
              <div>
                <p className="font-semibold text-fg">
                  AI assistant is not configured on the server
                </p>
                <p className="mt-0.5 text-muted">
                  Set{' '}
                  <code className="rounded bg-surface px-1 py-0.5 text-xs">GEMINI_API_KEY</code>{' '}
                  in the backend environment and restart the API. You can still read your
                  saved conversations.
                </p>
              </div>
            </div>
          )}

          <div className="flex-1 overflow-y-auto px-4 py-5 sm:px-6">
            <div className="mx-auto flex w-full max-w-3xl flex-col gap-5">
              {selectedDetailLoading ? (
                <div
                  className="flex min-h-[280px] flex-col items-center justify-center gap-3"
                  role="status"
                  aria-live="polite"
                >
                  <Spinner className="h-6 w-6" />
                  <p className="text-sm text-muted">Loading conversation…</p>
                </div>
              ) : selectedDetailError ? (
                <ErrorState
                  title="We couldn't load this conversation"
                  message={errorMessage(detailQuery.error)}
                  onRetry={() => void detailQuery.refetch()}
                />
              ) : showEmptyChat ? (
                <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-border px-6 py-10 text-center">
                  <span className="mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-primary/10 text-primary">
                    <Sparkles className="h-5 w-5" aria-hidden="true" />
                  </span>
                  <h2 className="text-base font-semibold text-fg">
                    How can I help you study today?
                  </h2>
                  <p className="mt-1.5 max-w-md text-sm leading-relaxed text-muted">
                    Ask about a concept, work through a problem step by step, or request an
                    explanation in English or Tamil. Replies are tailored to the programme,
                    year and learning style in your profile.
                  </p>
                  <div className="mt-5 flex w-full max-w-lg flex-col gap-2">
                    {STARTER_PROMPTS.map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        onClick={() => applyStarterPrompt(prompt)}
                        disabled={aiUnavailable}
                        className="rounded-xl border border-border bg-card px-4 py-2.5 text-left text-sm text-fg transition-colors hover:border-primary/40 hover:bg-surface disabled:cursor-not-allowed disabled:opacity-60"
                      >
                        {prompt}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                <>
                  {sortedMessages.map((message) => (
                    <MessageBubble
                      key={message.id}
                      role={message.role}
                      content={message.content}
                      citations={message.citations}
                      sources={message.sources}
                      onOpenSource={handleOpenSource}
                      meta={
                        message.role === 'assistant' && message.model
                          ? `${message.provider ?? 'AI'} · ${message.model}`
                          : null
                      }
                    />
                  ))}

                  {pending && (
                    <>
                      <MessageBubble role="user" content={pending.content} status="pending" />
                      <TypingIndicator />
                    </>
                  )}

                  {sendFailure && !pending && (
                    <>
                      <MessageBubble
                        role="user"
                        content={sendFailure.content}
                        status="failed"
                      />
                      <div
                        role="alert"
                        className="flex flex-col gap-3 rounded-xl border border-error/30 bg-error/5 p-4 sm:flex-row sm:items-center sm:justify-between"
                      >
                        <div className="flex items-start gap-2.5">
                          <AlertCircle
                            className="mt-0.5 h-4 w-4 shrink-0 text-error"
                            aria-hidden="true"
                          />
                          <div>
                            <p className="text-sm font-semibold text-fg">
                              Couldn&apos;t get a reply
                            </p>
                            <p className="mt-0.5 text-sm text-muted">{sendFailure.message}</p>
                            <p className="mt-1 text-xs text-muted">
                              Your message was not saved. Retrying will not create duplicate
                              messages.
                            </p>
                          </div>
                        </div>
                        <div className="flex shrink-0 flex-wrap items-center gap-2">
                          <button
                            type="button"
                            onClick={() => {
                              setInput(sendFailure.content);
                              setSendFailure(null);
                              window.setTimeout(() => inputRef.current?.focus(), 0);
                            }}
                            className="rounded-lg border border-border bg-card px-3 py-1.5 text-sm font-medium text-fg transition-colors hover:bg-surface"
                          >
                            Edit message
                          </button>
                          <button
                            type="button"
                            onClick={() => void deliver(sendFailure.content)}
                            disabled={isSending || aiUnavailable}
                            className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 text-sm font-medium text-primary-fg transition-colors hover:bg-primary-hover disabled:cursor-not-allowed disabled:opacity-60"
                          >
                            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                            Retry
                          </button>
                        </div>
                      </div>
                    </>
                  )}
                </>
              )}
              <div ref={endRef} />
            </div>
          </div>

          <form onSubmit={handleSubmit} className="border-t border-border bg-card px-4 py-3 sm:px-6 sm:py-4">
            <div className="mx-auto w-full max-w-3xl">
              {inputError && (
                <p role="alert" className="mb-2 text-xs font-medium text-error">
                  {inputError}
                </p>
              )}
              <DocumentPicker
                selectedIds={selectedDocumentIds}
                onChange={setSelectedDocumentIds}
                open={documentsOpen}
                onToggle={() => setDocumentsOpen((value) => !value)}
                disabled={composerDisabled}
              />
              <div className="flex items-end gap-2 rounded-2xl border border-border bg-bg/60 p-2 focus-within:border-primary">
                <label htmlFor="assistant-message-input" className="sr-only">
                  Message BrainBridge
                </label>
                <textarea
                  id="assistant-message-input"
                  ref={inputRef}
                  value={input}
                  onChange={(event) => {
                    setInput(event.target.value);
                    if (inputError) setInputError(null);
                  }}
                  onKeyDown={handleInputKeyDown}
                  rows={2}
                  maxLength={MAX_MESSAGE_LENGTH}
                  disabled={composerDisabled}
                  placeholder={
                    aiUnavailable
                      ? 'AI assistant is not configured on this server…'
                      : isSending
                        ? 'Waiting for a reply…'
                        : 'Ask a question about your course…'
                  }
                  className="max-h-40 min-h-[44px] flex-1 resize-none bg-transparent px-2.5 py-2 text-sm text-fg placeholder:text-muted/70 focus:outline-none disabled:cursor-not-allowed disabled:opacity-60"
                />
                <Button
                  type="submit"
                  disabled={composerDisabled || !input.trim()}
                  loading={isSending}
                  aria-label="Send message"
                  className="h-10 w-10 shrink-0 rounded-xl px-0"
                >
                  {!isSending && <Send className="h-4 w-4" aria-hidden="true" />}
                </Button>
              </div>
              <div className="mt-2 flex items-center justify-between gap-2 text-[11px] text-muted">
                <span>AI can make mistakes — verify important facts.</span>
                {input.length > MAX_MESSAGE_LENGTH - 500 && (
                  <span className="shrink-0 tabular-nums">
                    {input.length}/{MAX_MESSAGE_LENGTH}
                  </span>
                )}
              </div>
            </div>
          </form>
        </section>
      </div>
    </div>
  );
}
