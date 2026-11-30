import type { QueryClient } from '@tanstack/react-query';
import { create } from 'zustand';
import { CONFIRM_ABOVE_CALLS, assertNever } from 'shared';
import type { TextPage } from 'shared';
import { textsApi } from '@/lib/api/texts';
import { notifyUsageChanged } from '@/lib/api/core';
import { useRouter } from '@/lib/router';
import { errorMessage } from '@/lib/utils';
import { textCache } from './openText';
import { useReaderStore } from './readerStore';

/** Pages prepared (a PDF scan page rendered and uploaded) and read per request (at most
 *  READ_JOB_MAX_PAGES). */
const BATCH = 10;

interface ReadJobState {
  textId: string | null;
  /** Pages still to read, in order. */
  queue: string[];
  done: number;
  total: number;
  error: string | null;
  running: boolean;
  /** Pages read this session whose photo had no text (they stay unread). */
  empty: string[];
}

export const useReadJob = create<ReadJobState>()(() => ({
  textId: null,
  queue: [],
  done: 0,
  total: 0,
  error: null,
  running: false,
  empty: [],
}));

let controller: AbortController | null = null;

/** Stop the running job: the server stops spending; pages already read stay saved. */
export function stopReadJob() {
  controller?.abort();
}

/** Ask before a job above CONFIRM_ABOVE_CALLS calls; true when it may start. */
export function confirmRead(calls: number): boolean {
  return calls <= CONFIRM_ABOVE_CALLS || window.confirm(`Read ${calls} pages (${calls} AI calls)?`);
}

const isShowing = (textId: string) =>
  useRouter.getState().path === '/reader/read' && useReaderStore.getState().textId === textId;

/**
 * Stop the job once its Text has been shown and then is not (Back, another screen, another
 * Text). A job may start a moment before its Text opens (the Photo screen saves, then opens),
 * so only leaving counts. Returns the unsubscribe.
 */
function stopOnLeave(textId: string, abort: AbortController): () => void {
  let shown = isShowing(textId);
  const check = () => {
    if (isShowing(textId)) shown = true;
    else if (shown) abort.abort();
  };
  const offRouter = useRouter.subscribe(check);
  const offReader = useReaderStore.subscribe(check);
  return () => {
    offRouter();
    offReader();
  };
}

/**
 * Read `pages` of a Text: ONE paid vision call per page, started only from a tap. The caller
 * has already asked (`confirmRead`) above CONFIRM_ABOVE_CALLS. A page without a photo is
 * first given one by `imageFor` (a PDF scan page rendered on the device; free). One job at a
 * time; each page lands in the cached Text as it is read. Never retried: an error stops the
 * job and shows in the status row. Leaving the Text stops it.
 */
export async function runReadJob(
  qc: QueryClient,
  textId: string,
  pages: TextPage[],
  imageFor?: (page: TextPage) => Promise<Blob>
): Promise<void> {
  if (useReadJob.getState().running || pages.length === 0) return;
  const total = pages.length;
  const abort = new AbortController();
  controller = abort;
  const unsubscribe = stopOnLeave(textId, abort);
  useReadJob.setState({
    textId,
    queue: pages.map((p) => p.id),
    done: 0,
    total,
    error: null,
    running: true,
  });
  try {
    for (let i = 0; i < pages.length; i += BATCH) {
      const batch = pages.slice(i, i + BATCH);
      for (const page of batch) {
        if (abort.signal.aborted) return;
        if (!page.hasImage && imageFor) {
          const blob = await imageFor(page);
          textCache.page(qc, textId, await textsApi.putPageImage(textId, page.id, blob));
        }
      }
      const body = { pageIds: batch.map((p) => p.id), confirmedCalls: total };
      for await (const event of textsApi.readPages(textId, body, abort.signal)) {
        switch (event.type) {
          case 'page_read': {
            const page = event.data;
            textCache.page(qc, textId, page);
            useReadJob.setState((s) => {
              const empty = s.empty.filter((id) => id !== page.id);
              return {
                done: s.done + 1,
                queue: s.queue.filter((id) => id !== page.id),
                empty: page.content === null ? [...empty, page.id] : empty,
              };
            });
            break;
          }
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
  } catch (err) {
    if (!abort.signal.aborted) useReadJob.setState({ error: errorMessage(err) });
  } finally {
    unsubscribe();
    notifyUsageChanged();
    if (controller === abort) controller = null;
    useReadJob.setState({ running: false, queue: [] });
  }
}
