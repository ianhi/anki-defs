import { useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Loader2 } from 'lucide-react';
import type { Text, TextPage } from 'shared';
import { textsApi } from '@/lib/api/texts';
import { renderPageToBlob } from '@/lib/pdf';
import { cn } from '@/lib/utils';
import { Button } from '../ui/Button';
import { useImageInput } from '../photo/useImageInput';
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
  const job = useReadJob();
  const [error, setError] = useState<string | null>(null);
  const retakeRef = useRef<HTMLInputElement>(null);

  const isPdf = text.kind === 'pdf';
  const hasFile = text.pdf?.hasFile ?? false;
  // A page can be read when it has a photo, or (PDF) when the file is here to render it.
  const readable = (p: TextPage) => p.content === null && (p.hasImage || (isPdf && hasFile));
  const unread = text.pages.filter(readable);
  const pageNumber = text.pages.findIndex((p) => p.id === page.id) + 1;
  const mine = job.running && job.textId === text.id;
  const queued = mine && job.queue.includes(page.id);

  const imageFor = async (p: TextPage) => {
    const index = text.pages.findIndex((q) => q.id === p.id);
    return renderPageToBlob(await pdfDocFor(text.id), index + 1);
  };
  const read = (pages: TextPage[]) => {
    if (!confirmRead(pages.length)) return;
    setError(null);
    void runReadJob(queryClient, text.id, pages, isPdf ? imageFor : undefined);
  };

  const { handleFileSelect } = useImageInput((blob) => {
    setError(null);
    textsApi
      .putPageImage(text.id, page.id, blob)
      .then((p) => textCache.page(queryClient, text.id, p))
      .catch((err: unknown) => setError(err instanceof Error ? err.message : String(err)));
  }, setError);

  const status = queued
    ? `Reading ${job.done + 1}/${job.total}…`
    : (error ??
      (job.textId === text.id ? job.error : null) ??
      (job.empty.includes(page.id) ? 'No text found' : ''));
  const isError = !queued && (error !== null || (job.textId === text.id && job.error !== null));

  return (
    <div className="space-y-3">
      <div className="flex h-72 items-center justify-center overflow-hidden rounded-md border border-border bg-card text-sm text-muted-foreground">
        {page.hasImage ? (
          <img
            src={textsApi.pageImageUrl(text.id, page)}
            alt={`Page ${pageNumber}`}
            className="h-full w-full object-contain"
          />
        ) : isPdf && !hasFile ? (
          'Not read yet · no file'
        ) : (
          'Not read yet'
        )}
      </div>
      <p
        className={cn('min-h-5 text-xs', isError ? 'text-destructive' : 'text-muted-foreground')}
        role={isError ? 'alert' : undefined}
      >
        {status}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        {readable(page) && (
          <Button size="sm" disabled={job.running} onClick={() => read([page])}>
            {queued && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            Read page {pageNumber} (1 AI call)
          </Button>
        )}
        {mine ? (
          <Button size="sm" variant="outline" onClick={stopReadJob}>
            Stop
          </Button>
        ) : (
          unread.length > 1 && (
            <Button size="sm" variant="outline" disabled={job.running} onClick={() => read(unread)}>
              Read all ({unread.length} AI calls)
            </Button>
          )
        )}
        {text.kind === 'notes' && page.hasImage && (
          <>
            <input
              ref={retakeRef}
              type="file"
              accept="image/*"
              capture="environment"
              className="hidden"
              onChange={handleFileSelect}
            />
            <Button
              size="sm"
              variant="ghost"
              disabled={queued}
              onClick={() => retakeRef.current?.click()}
            >
              Retake
            </Button>
          </>
        )}
      </div>
    </div>
  );
}
