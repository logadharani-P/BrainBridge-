import type { ReactNode } from 'react';
import { Bot, ExternalLink, UserRound } from 'lucide-react';

import type { Citation } from '@/types/api';

export interface MessageBubbleProps {
  role: 'user' | 'assistant';
  content: string;
  meta?: string | null;
  status?: 'sent' | 'pending' | 'failed';
  citations?: Citation[];
  sources?: Citation[];
  onOpenSource?: (citation: Citation) => void;
}

/** Render a small, safe subset of Markdown (fenced code, headings, lists, bold, inline code). */
function renderInline(text: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let lastIndex = 0;
  let key = 0;
  let match: RegExpExecArray | null;

  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(text.slice(lastIndex, match.index));
    }
    const token = match[0];
    if (token.startsWith('**')) {
      nodes.push(
        <strong key={`b-${key++}`} className="font-semibold">
          {token.slice(2, -2)}
        </strong>,
      );
    } else {
      nodes.push(
        <code
          key={`c-${key++}`}
          className="rounded bg-surface px-1 py-0.5 font-mono text-[0.85em] text-fg"
        >
          {token.slice(1, -1)}
        </code>,
      );
    }
    lastIndex = pattern.lastIndex;
  }
  if (lastIndex < text.length) nodes.push(text.slice(lastIndex));
  return nodes;
}

function TextBlock({ text }: { text: string }) {
  const lines = text.split('\n');
  return (
    <div className="space-y-1.5">
      {lines.map((line, index) => {
        const trimmed = line.trim();
        if (!trimmed) {
          return <div key={`gap-${index}`} className="h-1" aria-hidden="true" />;
        }
        const heading = /^#{1,4}\s+(.*)$/.exec(trimmed);
        if (heading) {
          return (
            <p key={`h-${index}`} className="font-semibold text-fg">
              {renderInline(heading[1])}
            </p>
          );
        }
        const bullet = /^[-*•]\s+(.*)$/.exec(trimmed);
        if (bullet) {
          return (
            <div key={`ul-${index}`} className="flex gap-2">
              <span
                className="mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full bg-current opacity-60"
                aria-hidden="true"
              />
              <span className="min-w-0 flex-1">{renderInline(bullet[1])}</span>
            </div>
          );
        }
        const numbered = /^(\d+)[.)]\s+(.*)$/.exec(trimmed);
        if (numbered) {
          return (
            <div key={`ol-${index}`} className="flex gap-2">
              <span className="w-5 shrink-0 text-right tabular-nums text-muted">
                {numbered[1]}.
              </span>
              <span className="min-w-0 flex-1">{renderInline(numbered[2])}</span>
            </div>
          );
        }
        return <p key={`p-${index}`}>{renderInline(trimmed)}</p>;
      })}
    </div>
  );
}

interface ContentBlock {
  type: 'text' | 'code';
  content: string;
}

function parseContent(content: string): ContentBlock[] {
  const blocks: ContentBlock[] = [];
  const fence = /```([^\n`]*)\n?([\s\S]*?)```/g;
  let cursor = 0;
  let match: RegExpExecArray | null;

  while ((match = fence.exec(content)) !== null) {
    if (match.index > cursor) {
      blocks.push({ type: 'text', content: content.slice(cursor, match.index) });
    }
    blocks.push({ type: 'code', content: match[2].replace(/\n$/, '') });
    cursor = fence.lastIndex;
  }
  if (cursor < content.length) {
    blocks.push({ type: 'text', content: content.slice(cursor) });
  }
  return blocks.length > 0 ? blocks : [{ type: 'text', content }];
}

export function MessageBody({ content }: { content: string }) {
  const blocks = parseContent(content);
  return (
    <div className="space-y-3 text-sm leading-relaxed">
      {blocks.map((block, index) => {
        if (block.type === 'code') {
          return (
            <pre
              key={`code-${index}`}
              className="overflow-x-auto rounded-lg border border-border bg-surface p-3 text-xs leading-relaxed text-fg"
            >
              <code className="font-mono">{block.content}</code>
            </pre>
          );
        }
        if (!block.content.trim()) return null;
        return (
          <TextBlock
            key={`text-${index}`}
            text={block.content.replace(/^\n+|\n+$/g, '')}
          />
        );
      })}
    </div>
  );
}

export function MessageBubble({
  role,
  content,
  meta,
  status = 'sent',
  citations = [],
  sources = [],
  onOpenSource,
}: MessageBubbleProps) {
  if (role === 'user') {
    return (
      <article
        aria-label={status === 'failed' ? 'Your message (not sent)' : 'Your message'}
        className="flex justify-end gap-2.5"
      >
        <div className="flex max-w-[88%] flex-col items-end gap-1">
          <div
            className={[
              'rounded-2xl rounded-tr-md bg-primary px-4 py-3 text-primary-fg',
              status === 'pending' ? 'opacity-80' : '',
              status === 'failed' ? 'border border-error/60 opacity-80' : '',
            ]
              .filter(Boolean)
              .join(' ')}
          >
            <MessageBody content={content} />
          </div>
          {status === 'pending' && (
            <span className="text-[11px] text-muted" role="status">
              Sending…
            </span>
          )}
          {status === 'failed' && (
            <span className="inline-flex items-center gap-1 text-[11px] font-medium text-error">
              Not sent
            </span>
          )}
        </div>
        <span
          className="mt-0.5 hidden h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary/10 text-primary sm:flex"
          aria-hidden="true"
        >
          <UserRound className="h-4 w-4" />
        </span>
      </article>
    );
  }

  return (
    <article aria-label="Assistant message" className="flex items-start gap-2.5">
      <span
        className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary text-primary-fg"
        aria-hidden="true"
      >
        <Bot className="h-4 w-4" />
      </span>
      <div className="flex min-w-0 max-w-[88%] flex-col items-start gap-1">
        <div className="rounded-2xl rounded-tl-md border border-border bg-surface/70 px-4 py-3 text-fg">
          <MessageBody content={content} />
        </div>
        {sources.length > 0 && (
          <div
            aria-label="Answer sources"
            className="w-full rounded-xl border border-border bg-card/60 px-3 py-2.5"
          >
            <p className="text-[11px] font-semibold uppercase tracking-wide text-muted">
              Sources from your documents
            </p>
            <ul className="mt-1.5 flex flex-wrap gap-1.5">
              {sources.map((source, index) => (
                <li key={`${source.document_id}-${source.chunk_index ?? index}-${index}`}>
                  {onOpenSource ? (
                    <button
                      type="button"
                      onClick={() => onOpenSource(source)}
                      className="inline-flex items-center gap-1 rounded-lg border border-primary/20 bg-primary/5 px-2 py-1 text-[11px] font-medium text-primary transition-colors hover:bg-primary/10"
                      aria-label={`Open cited source ${source.label}`}
                      title={
                        source.section_title
                          ? `${source.label} · ${source.section_title}`
                          : source.label
                      }
                    >
                      {source.label}
                      <ExternalLink className="h-3 w-3" aria-hidden="true" />
                    </button>
                  ) : (
                    <span className="inline-flex rounded-lg border border-border bg-surface px-2 py-1 text-[11px] font-medium text-fg">
                      {source.label}
                    </span>
                  )}
                </li>
              ))}
            </ul>
            {citations.length > 0 && (
              <p className="mt-1.5 text-[11px] text-muted">
                Every bracketed citation was verified against your uploaded document.
              </p>
            )}
          </div>
        )}
        <div className="flex flex-wrap items-center gap-2 px-1 text-[11px] text-muted">
          <span className="font-medium text-fg/80">BrainBridge</span>
          {meta && <span>{meta}</span>}
        </div>
      </div>
    </article>
  );
}

export function TypingIndicator() {
  return (
    <div className="flex items-start gap-2.5" role="status" aria-live="polite">
      <span
        className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary text-primary-fg"
        aria-hidden="true"
      >
        <Bot className="h-4 w-4" />
      </span>
      <div className="rounded-2xl rounded-tl-md border border-border bg-surface/70 px-4 py-3">
        <span className="sr-only">BrainBridge is thinking…</span>
        <span className="flex items-center gap-1" aria-hidden="true">
          <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-muted [animation-delay:-0.3s]" />
          <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-muted [animation-delay:-0.15s]" />
          <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-muted" />
        </span>
      </div>
    </div>
  );
}
