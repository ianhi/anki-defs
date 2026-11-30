import type { QueryClient } from '@tanstack/react-query';
import { create } from 'zustand';
import { CONFIRM_ABOVE_CALLS, READ_JOB_MAX_PAGES, assertNever } from 'shared';
import type { TextPage } from 'shared';
import { textsApi } from '@/lib/api/texts';
import { notifyUsageChanged } from '@/lib/api/core';
import { textCache } from './openText';

/** Pages prepared (a PDF scan page rendered and uploaded) and read per request. */
const BATCH = Math.min(10, READ_JOB_MAX_PAGES);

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

/**
 * Read `pages` of a Text: ONE paid vision call per page, started only from a tap. The caller
 * has already asked (`confirmRead`) above CONFIRM_ABOVE_CALLS. A page without a photo is
 * first given one by `imageFor` (a PDF scan page rendered on the device; free). One job at a
 * time; each page lands in the cached Text as it is read. Never retried: an error stops the
 * job and shows in the status row.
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
          case 'page_read':
            textCache.page(qc, textId, event.data);
            useReadJob.setState((s) => ({
              done: s.done + 1,
              queue: s.queue.filter((id) => id !== event.data.id),
              empty:
                event.data.content === null
                  ? [...s.empty.filter((id) => id !== event.data.id), event.data.id]
                  : s.empty.filter((id) => id !== event.data.id),
            }));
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
  } catch (err) {
    if (!abort.signal.aborted) {
      useReadJob.setState({ error: err instanceof Error ? err.message : String(err) });
    }
  } finally {
    notifyUsageChanged();
    if (controller === abort) controller = null;
    useReadJob.setState({ running: false, queue: [] });
  }
}
