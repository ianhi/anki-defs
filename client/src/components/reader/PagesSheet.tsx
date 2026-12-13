import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { ArrowDown, ArrowUp, Camera, FileText, Mic, Trash2, X } from 'lucide-react';
import { TEXT_KIND_RULES } from 'shared';
import type { Text, TextPage } from 'shared';
import { textsApi } from '@/lib/api/texts';
import { useRouter } from '@/lib/router';
import { cn, errorMessage } from '@/lib/utils';
import { Button } from '../ui/Button';
import { goToPage, textCache } from './openText';
import { useReaderStore } from './readerStore';
import { usePhotoSource } from './sourceStore';

const PREVIEW_CHARS = 48;

/** Adds pages at the end of `text`: from photos (the Photo screen) or typed text (Paste).
 *  Free; reading new photo pages is a tap on the Photo screen. */
export function useAddPages(text: Text) {
  const navigate = useRouter((s) => s.navigate);
  const last = text.pages[text.pages.length - 1]?.id ?? null;
  return {
    addPhotos: () => {
      usePhotoSource.getState().start({ textId: text.id, title: text.title, after: last });
      navigate('/reader/read/photo');
    },
    addText: () => {
      useReaderStore.getState().startAddPage(last);
      navigate('/reader/read/paste');
    },
  };
}

/** The add-pages buttons, in the Pages sheet and at the end of a Text's last page. */
export function AddPagesButtons({ text }: { text: Text }) {
  const { addPhotos, addText } = useAddPages(text);
  return (
    <div className="flex flex-wrap gap-2">
      <Button size="sm" onClick={addPhotos}>
        <Camera className="mr-2 h-4 w-4" />
        Add photos
      </Button>
      <Button size="sm" variant="outline" onClick={addText}>
        <FileText className="mr-2 h-4 w-4" />
        Add text
      </Button>
    </div>
  );
}

function preview(page: TextPage): string {
  if (page.content === null) return 'Not read yet';
  const line = page.content.trim().split('\n')[0] ?? '';
  return line.length > PREVIEW_CHARS ? `${line.slice(0, PREVIEW_CHARS)}…` : line;
}

/**
 * A Text's pages: open one, move it, delete it (asks first), or add pages from photos or text
 * at the end. Everything here is free; reading new photo pages is a tap on the Photo screen.
 */
export function PagesSheet({
  text,
  currentPageId,
  onClose,
}: {
  text: Text;
  currentPageId: string;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const rules = TEXT_KIND_RULES[text.kind];
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const recorded = new Set(text.recordings.flatMap((r) => r.segments.map((s) => s.pageId)));

  const act = async (job: () => Promise<void>) => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await job();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const move = (i: number, by: -1 | 1) =>
    act(async () => {
      const page = text.pages[i];
      // Up: after the page two places earlier (or first); down: after the next page.
      const after = by < 0 ? (text.pages[i - 2]?.id ?? null) : text.pages[i + 1]?.id;
      if (!page || after === undefined) return;
      await textsApi.updatePage(text.id, page.id, { after });
      textCache.movePage(queryClient, text.id, page.id, after);
    });

  const remove = (i: number) =>
    act(async () => {
      const page = text.pages[i];
      if (!page || !window.confirm(`Delete page ${i + 1}?`)) return;
      await textsApi.deletePage(text.id, page.id);
      if (page.id === currentPageId) {
        const next = text.pages[i + 1] ?? text.pages[i - 1];
        if (next) goToPage(queryClient, text.id, next.id);
      }
      textCache.removePage(queryClient, text.id, page.id);
    });

  return (
    <div className="fixed inset-0 z-40 flex items-end justify-center bg-black/40 sm:items-center">
      <div className="flex max-h-[80vh] w-full max-w-lg flex-col rounded-t-lg bg-background shadow-lg sm:rounded-lg">
        <div className="flex items-center justify-between border-b border-border px-4 py-2">
          <span className="text-sm font-medium">Pages</span>
          <Button variant="ghost" size="sm" aria-label="Close" onClick={onClose}>
            <X className="h-4 w-4" />
          </Button>
        </div>
        <ol className="flex-1 overflow-y-auto">
          {text.pages.map((page, i) => (
            <li
              key={page.id}
              className={cn(
                'flex items-center gap-2 border-b border-border px-2 py-1',
                page.id === currentPageId && 'bg-accent'
              )}
            >
              <button
                type="button"
                className="flex min-w-0 flex-1 items-center gap-2 py-2 text-left text-sm"
                onClick={() => {
                  goToPage(queryClient, text.id, page.id);
                  onClose();
                }}
              >
                <span className="w-6 shrink-0 text-right text-xs text-muted-foreground">
                  {i + 1}
                </span>
                {page.origin === 'photo' ? (
                  <Camera className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                ) : (
                  <FileText className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                )}
                <span className={cn('truncate', page.content === null && 'text-muted-foreground')}>
                  {preview(page)}
                </span>
                {recorded.has(page.id) && (
                  <Mic
                    className="h-3.5 w-3.5 shrink-0 text-muted-foreground"
                    aria-label="Recorded"
                  />
                )}
              </button>
              {rules.movePages && (
                <>
                  <Button
                    variant="ghost"
                    size="sm"
                    aria-label={`Move page ${i + 1} up`}
                    disabled={busy || i === 0}
                    onClick={() => void move(i, -1)}
                  >
                    <ArrowUp className="h-4 w-4" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    aria-label={`Move page ${i + 1} down`}
                    disabled={busy || i === text.pages.length - 1}
                    onClick={() => void move(i, 1)}
                  >
                    <ArrowDown className="h-4 w-4" />
                  </Button>
                </>
              )}
              {rules.deletePages && (
                <Button
                  variant="ghost"
                  size="sm"
                  aria-label={`Delete page ${i + 1}`}
                  disabled={busy || text.pages.length <= 1}
                  onClick={() => void remove(i)}
                >
                  <Trash2 className="h-4 w-4" />
                </Button>
              )}
            </li>
          ))}
        </ol>
        <p className="min-h-5 px-4 text-xs text-destructive" role={error ? 'alert' : undefined}>
          {error ?? ''}
        </p>
        {rules.addPages && (
          <div className="px-4 pb-4">
            <AddPagesButtons text={text} />
          </div>
        )}
      </div>
    </div>
  );
}
