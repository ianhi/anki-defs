import { useEffect, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, Loader2 } from 'lucide-react';
import { readerApi } from '@/lib/api/reader';
import { renderPageToBlob } from '@/lib/pdf';
import { cn } from '@/lib/utils';
import { Button } from '../ui/Button';
import { openPage, pageSource } from '../reader/pdfReading';
import { usePdfSource } from '../reader/sourceStore';

/**
 * A PDF read page by page (a scan, or a text PDF without chapters). Opening a page and
 * moving between pages never makes a request. The only paid call is the "from the image"
 * button: it renders that one page, sends it through the Reader's transcribe route (the
 * server saves the text per PDF, page and language) and is never retried.
 */
export function PdfPageStep({
  deck,
  expectedScript,
  cardsReason,
}: {
  deck: string;
  expectedScript: string | undefined;
  /** Why "Make cards" is unavailable, shown next to the disabled button. */
  cardsReason: string;
}) {
  const pdf = usePdfSource((s) => s.pdf);
  const page = usePdfSource((s) => s.page);
  const pageTexts = usePdfSource((s) => s.pageTexts);
  const setPage = usePdfSource((s) => s.setPage);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const busyRef = useRef(false);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  if (!pdf) return null;
  const src = pageSource(pdf, pageTexts, page, expectedScript);
  const hasFreeText = src.kind === 'saved' || src.kind === 'embedded';

  const go = (to: number) => {
    setError(null);
    setPage(to);
  };

  const readFromImage = async () => {
    if (busyRef.current || !deck) return;
    busyRef.current = true;
    setBusy(true);
    setError(null);
    const target = page;
    try {
      const blob = await renderPageToBlob(pdf.doc, target);
      const { text } = await readerApi.transcribe(blob, deck, { hash: pdf.hash, page: target });
      if (!text.trim()) {
        if (alive.current) setError(`No text found on page ${target}.`);
        return;
      }
      usePdfSource.getState().addPageText(target, text);
      if (alive.current) openPage(target, expectedScript);
    } catch (err) {
      if (alive.current) setError(err instanceof Error ? err.message : String(err));
    } finally {
      busyRef.current = false;
      if (alive.current) setBusy(false);
    }
  };

  const status = busy
    ? `Reading page ${page}, this takes a few seconds…`
    : (error ??
      (src.kind === 'suspect'
        ? 'The text in this PDF looks wrong on this page (not the deck’s script).'
        : ''));

  return (
    <div className="max-w-3xl mx-auto space-y-3">
      <div className="flex items-center justify-between gap-2">
        <Button
          variant="outline"
          size="sm"
          disabled={busy || page <= 1}
          onClick={() => go(page - 1)}
        >
          <ChevronLeft className="mr-1 h-4 w-4" />
          Previous
        </Button>
        <span className="text-sm text-muted-foreground">
          Page {page} of {pdf.numPages}
        </span>
        <Button
          variant="outline"
          size="sm"
          disabled={busy || page >= pdf.numPages}
          onClick={() => go(page + 1)}
        >
          Next
          <ChevronRight className="ml-1 h-4 w-4" />
        </Button>
      </div>

      <div className="h-56 overflow-y-auto rounded-md border border-border bg-card p-3 text-sm whitespace-pre-wrap">
        {src.text ? (
          src.text
        ) : (
          <span className="text-muted-foreground">
            This page has not been read yet. Reading it makes 1 AI call, once, when you tap.
          </span>
        )}
      </div>

      <p
        className={cn('min-h-10 text-xs', error ? 'text-destructive' : 'text-muted-foreground')}
        role={error ? 'alert' : undefined}
      >
        {status}
      </p>

      <div className="flex flex-wrap items-center gap-2">
        {hasFreeText ? (
          <Button size="sm" disabled={busy} onClick={() => openPage(page, expectedScript)}>
            Read page {page}
          </Button>
        ) : (
          <Button size="sm" disabled={busy || !deck} onClick={() => void readFromImage()}>
            {busy && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            {src.kind === 'suspect'
              ? `Read page ${page} from the image (1 AI call)`
              : `Read page ${page} (1 AI call)`}
          </Button>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="outline" disabled>
          Make cards
        </Button>
        <span className="text-xs text-muted-foreground">{cardsReason}</span>
      </div>
    </div>
  );
}
