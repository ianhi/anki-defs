import { useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Loader2 } from 'lucide-react';
import { CONFIRM_ABOVE_CALLS, TRANSCRIBE_BATCH_PAGES, assertNever } from 'shared';
import type { TextWithPages } from 'shared';
import { TEXTS_QUERY_KEY, textQueryKey, textsApi } from '@/lib/api/texts';
import { notifyUsageChanged } from '@/lib/api/core';
import { renderPageToBlob } from '@/lib/pdf';
import { cn } from '@/lib/utils';
import { Button } from '../ui/Button';
import { pdfDocFor } from './pdfDoc';

/**
 * A page that has not been read yet (a scan). Showing it makes no request. The two buttons
 * are the only paid actions: "Read page N" renders that page and makes ONE vision call;
 * "Read all" asks the server for the count (free), asks first above `CONFIRM_ABOVE_CALLS`,
 * then sends the unread pages in batches under that one confirmed total. Neither retries;
 * leaving or Stop aborts the stream (the server stops spending), and every page that landed
 * is already saved.
 */
export function UnreadPage({ text, page }: { text: TextWithPages; page: number }) {
  const queryClient = useQueryClient();
  const busyRef = useRef(false);
  const abortRef = useRef<AbortController | null>(null);
  const [mode, setMode] = useState<'idle' | 'page' | 'all'>('idle');
  const [progress, setProgress] = useState({ done: 0, total: 0 });
  const [error, setError] = useState<string | null>(null);

  useEffect(() => () => abortRef.current?.abort(), []);

  const unread = text.pages.filter((p) => p.content === null).map((p) => p.index);
  const hasFile = text.pdf?.hasFile ?? false;
  const busy = mode !== 'idle';

  const applyPage = (index: number, content: string) => {
    queryClient.setQueryData<TextWithPages>(
      textQueryKey(text.id),
      (t) =>
        t && {
          ...t,
          pages: t.pages.map((p) => (p.index === index ? { ...p, content } : p)),
        }
    );
    void queryClient.invalidateQueries({ queryKey: TEXTS_QUERY_KEY });
  };

  const run = async (kind: 'page' | 'all', job: (signal: AbortSignal) => Promise<void>) => {
    if (busyRef.current) return;
    busyRef.current = true;
    const controller = new AbortController();
    abortRef.current = controller;
    setMode(kind);
    setError(null);
    try {
      await job(controller.signal);
    } catch (err) {
      if (!controller.signal.aborted) setError(err instanceof Error ? err.message : String(err));
    } finally {
      notifyUsageChanged();
      busyRef.current = false;
      abortRef.current = null;
      setMode('idle');
    }
  };

  const readPage = () =>
    run('page', async () => {
      const blob = await renderPageToBlob(await pdfDocFor(text.id), page + 1);
      const { text: content } = await textsApi.transcribePage(text.id, page, blob);
      if (!content.trim()) throw new Error('No text found');
      applyPage(page, content);
    });

  const readAll = () =>
    run('all', async (signal) => {
      const total = await textsApi.estimateTranscribeAll(text.id);
      if (total === 0) return;
      if (
        total > CONFIRM_ABOVE_CALLS &&
        !window.confirm(`Read ${total} pages (${total} AI calls)?`)
      ) {
        return;
      }
      const doc = await pdfDocFor(text.id);
      setProgress({ done: 0, total });
      let done = 0;
      for (let i = 0; i < unread.length; i += TRANSCRIBE_BATCH_PAGES) {
        const images = [];
        for (const index of unread.slice(i, i + TRANSCRIBE_BATCH_PAGES)) {
          if (signal.aborted) return;
          images.push({ index, blob: await renderPageToBlob(doc, index + 1) });
        }
        for await (const event of textsApi.transcribeAll(text.id, images, total, signal)) {
          switch (event.type) {
            case 'page_read':
              done++;
              setProgress({ done, total });
              if (event.data.content) applyPage(event.data.index, event.data.content);
              break;
            case 'usage':
            case 'done':
              break;
            case 'error':
              throw new Error(event.data);
            case 'circuit_open':
              throw new Error(event.data.message);
            default:
              assertNever(event);
          }
        }
      }
    });

  const status =
    mode === 'page'
      ? `Reading page ${page + 1}…`
      : mode === 'all'
        ? `Reading ${progress.done}/${progress.total}…`
        : (error ?? '');

  return (
    <div className="space-y-3">
      <div className="flex h-56 items-center justify-center rounded-md border border-border bg-card text-sm text-muted-foreground">
        {hasFile ? 'Not read yet' : 'Not read yet · no file'}
      </div>
      <p
        className={cn('min-h-5 text-xs', error ? 'text-destructive' : 'text-muted-foreground')}
        role={error ? 'alert' : undefined}
      >
        {status}
      </p>
      {hasFile && (
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" disabled={busy} onClick={() => void readPage()}>
            {mode === 'page' && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            Read page {page + 1} (1 AI call)
          </Button>
          {mode === 'all' ? (
            <Button size="sm" variant="outline" onClick={() => abortRef.current?.abort()}>
              Stop
            </Button>
          ) : (
            <Button size="sm" variant="outline" disabled={busy} onClick={() => void readAll()}>
              Read all ({unread.length} AI calls)
            </Button>
          )}
        </div>
      )}
    </div>
  );
}
