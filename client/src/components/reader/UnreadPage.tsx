import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Loader2 } from 'lucide-react';
import { TEXT_KIND_RULES } from 'shared';
import type { Text, TextPage } from 'shared';
import { textsApi } from '@/lib/api/texts';
import { renderPageToBlob } from '@/lib/pdf';
import { cn, errorMessage } from '@/lib/utils';
import { Button } from '../ui/Button';
import { usePhotoPicker } from '../photo/usePhotoPicker';
import { pdfDocFor } from './pdfDoc';
import { textCache } from './openText';
import { confirmRead, runReadJob, stopReadJob, useReadJob } from './readJob';

/**
 * A page not read yet: a photo page (its kept photo shows) or a PDF scan page. Showing it
 * makes no request. The read buttons are the only paid actions (one vision call per page,
 * through the one read job; "Read all" asks first above CONFIRM_ABOVE_CALLS). A PDF page is
 * rendered on the device and uploaded as its photo first (free). "Retake" replaces a photo
 * (free). Nothing retries; Stop or leaving the Text stops the job.
 */
export function UnreadPage({ text, page }: { text: Text; page: TextPage }) {
  const queryClient = useQueryClient();
  const jobMine = useReadJob((s) => s.textId === text.id);
  const running = useReadJob((s) => s.running);
  const queued = useReadJob((s) => s.running && s.textId === text.id && s.queue.includes(page.id));
  const progress = useReadJob((s) => `${s.done + 1}/${s.total}`);
  const jobError = useReadJob((s) => (s.textId === text.id ? s.error : null));
  const empty = useReadJob((s) => s.empty.includes(page.id));
  const [error, setError] = useState<string | null>(null);

  const rules = TEXT_KIND_RULES[text.kind];
  const hasFile = text.pdf?.hasFile ?? false;
  // A page can be read when it has a photo, or when one can be rendered here (a PDF scan).
  const readable = (p: TextPage) =>
    p.content === null && (p.hasImage || (rules.scanPages && hasFile));
  const unread = text.pages.filter(readable);
  const pageNumber = text.pages.findIndex((p) => p.id === page.id) + 1;

  const imageFor = async (p: TextPage) => {
    const index = text.pages.findIndex((q) => q.id === p.id);
    return renderPageToBlob(await pdfDocFor(text.id), index + 1);
  };
  const read = (pages: TextPage[]) => {
    if (!confirmRead(pages.length)) return;
    setError(null);
    void runReadJob(queryClient, text.id, pages, rules.scanPages ? imageFor : undefined);
  };

  const retake = usePhotoPicker(
    (blob) => {
      setError(null);
      textsApi
        .putPageImage(text.id, page.id, blob)
        .then((p) => textCache.page(queryClient, text.id, p))
        .catch((err: unknown) => setError(errorMessage(err)));
    },
    setError,
    { paste: false }
  );

  const errorText = queued ? null : (error ?? jobError);
  const status = queued ? `Reading ${progress}…` : (errorText ?? (empty ? 'No text found' : ''));

  return (
    <div className="space-y-3">
      <div className="flex h-72 items-center justify-center overflow-hidden rounded-md border border-border bg-card text-sm text-muted-foreground">
        {page.hasImage ? (
          <img
            src={textsApi.pageImageUrl(text.id, page)}
            alt={`Page ${pageNumber}`}
            className="h-full w-full object-contain"
          />
        ) : rules.scanPages && !hasFile ? (
          'Not read yet · no file'
        ) : (
          'Not read yet'
        )}
      </div>
      <p
        className={cn('min-h-5 text-xs', errorText ? 'text-destructive' : 'text-muted-foreground')}
        role={errorText ? 'alert' : undefined}
      >
        {status}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        {readable(page) && (
          <Button size="sm" disabled={running} onClick={() => read([page])}>
            {queued && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            Read page {pageNumber} (1 AI call)
          </Button>
        )}
        {running && jobMine ? (
          <Button size="sm" variant="outline" onClick={stopReadJob}>
            Stop
          </Button>
        ) : (
          unread.length > 1 && (
            <Button size="sm" variant="outline" disabled={running} onClick={() => read(unread)}>
              Read all ({unread.length} AI calls)
            </Button>
          )
        )}
        {rules.retakePhotos && page.hasImage && (
          <>
            {retake.input}
            <Button size="sm" variant="ghost" disabled={queued} onClick={retake.takePhoto}>
              Retake
            </Button>
          </>
        )}
      </div>
    </div>
  );
}
