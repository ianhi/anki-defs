import type { QueryClient } from '@tanstack/react-query';
import type { Recording, Text, TextHead, TextPage, WordMark } from 'shared';
import { TEXTS_QUERY_KEY, textQueryKey, textsApi } from '@/lib/api/texts';
import { createLogger } from '@/lib/logger';
import { useRouter } from '@/lib/router';
import { useReaderStore } from './readerStore';

const log = createLogger('Reader');

/**
 * The open Text lives in ONE place: the query cache under `textQueryKey(id)`, filled by a free
 * `GET` when it is opened. Every change answers with only what it changed, and the helpers
 * here patch that into the cached Text, so every view reads the same copy.
 */

/** The page shown: the reader's page, else the Text's last page, else the first. */
export function currentPageIndex(text: Text, pageId: string | null): number {
  const at = (id: string | null) => (id ? text.pages.findIndex((p) => p.id === id) : -1);
  const shown = at(pageId);
  if (shown >= 0) return shown;
  return Math.max(0, at(text.lastPageId));
}

/** Where pages go after page `after` (null = first, undefined = last, unknown = last). */
function slot(pages: TextPage[], after: string | null | undefined): number {
  if (after === null) return 0;
  const i = after === undefined ? -1 : pages.findIndex((p) => p.id === after);
  return i < 0 ? pages.length : i + 1;
}

function patch(qc: QueryClient, id: string, fn: (t: Text) => Text) {
  qc.setQueryData<Text>(textQueryKey(id), (t) => (t ? fn(t) : t));
}

/** The library rows count pages, reads and recordings: refetch them after a change (free). */
const refreshLibrary = (qc: QueryClient) =>
  void qc.invalidateQueries({ queryKey: TEXTS_QUERY_KEY });

export const textCache = {
  /** Put a whole Text in the cache (a create, a GET). */
  put(qc: QueryClient, text: Text) {
    qc.setQueryData(textQueryKey(text.id), text);
    refreshLibrary(qc);
  },
  /** Put a Text's head in; one older than the cached copy (a late reply) is ignored. */
  head(qc: QueryClient, head: TextHead) {
    patch(qc, head.id, (t) => (head.updatedAt < t.updatedAt ? t : { ...t, ...head }));
    refreshLibrary(qc);
  },
  /** Insert new pages after `after` (null = first, undefined = last), as the server did. */
  insertPages(qc: QueryClient, id: string, pages: TextPage[], after?: string | null) {
    patch(qc, id, (t) => {
      const i = slot(t.pages, after);
      return { ...t, pages: [...t.pages.slice(0, i), ...pages, ...t.pages.slice(i)] };
    });
    refreshLibrary(qc);
  },
  /** Replace one page (edit, read, retake), keeping its place. */
  /** Put a page in; a copy older than the cached one (a late response) is ignored. */
  page(qc: QueryClient, id: string, page: TextPage) {
    patch(qc, id, (t) => ({
      ...t,
      pages: t.pages.map((p) => (p.id === page.id && p.revision <= page.revision ? page : p)),
    }));
    refreshLibrary(qc);
  },
  /** Move a page after `after` (null = first). */
  movePage(qc: QueryClient, id: string, pageId: string, after: string | null) {
    patch(qc, id, (t) => {
      const page = t.pages.find((p) => p.id === pageId);
      if (!page) return t;
      const rest = t.pages.filter((p) => p.id !== pageId);
      const i = slot(rest, after);
      return { ...t, pages: [...rest.slice(0, i), page, ...rest.slice(i)] };
    });
  },
  removePage(qc: QueryClient, id: string, pageId: string) {
    patch(qc, id, (t) => ({
      ...t,
      pages: t.pages.filter((p) => p.id !== pageId),
      lastPageId: t.lastPageId === pageId ? null : t.lastPageId,
      recordings: t.recordings.map((r) => ({
        ...r,
        segments: r.segments.filter((s) => s.pageId !== pageId),
      })),
    }));
    refreshLibrary(qc);
  },
  /** A mark only upgrades (`lookedUp` → `added`), as on the server: a late reply never
   *  downgrades it. */
  mark(qc: QueryClient, id: string, mark: WordMark) {
    patch(qc, id, (t) => {
      const held = t.marks.find((m) => m.surface === mark.surface);
      if (held?.state === 'added') return t;
      return { ...t, marks: [...t.marks.filter((m) => m.surface !== mark.surface), mark] };
    });
  },
  recording(qc: QueryClient, id: string, recording: Recording) {
    patch(qc, id, (t) => {
      const known = t.recordings.some((r) => r.id === recording.id);
      return {
        ...t,
        recordings: known
          ? t.recordings.map((r) => (r.id === recording.id ? recording : r))
          : [...t.recordings, recording],
      };
    });
    refreshLibrary(qc);
  },
  removeRecording(qc: QueryClient, id: string, recId: string) {
    patch(qc, id, (t) => ({ ...t, recordings: t.recordings.filter((r) => r.id !== recId) }));
    refreshLibrary(qc);
  },
};

/** Per Text, the page to save once the save in flight is done (null: none waiting). */
const pendingLastPage = new Map<string, string | null>();

/**
 * Remember the page shown so reopening resumes there (free; a failure is only logged). One
 * save per Text at a time, the latest page sent last, so a page turned to earlier can never
 * land after it.
 */
function saveLastPage(qc: QueryClient, id: string, pageId: string) {
  if (pendingLastPage.has(id)) {
    pendingLastPage.set(id, pageId);
    return;
  }
  pendingLastPage.set(id, null);
  textsApi
    .update(id, { lastPageId: pageId })
    .then((head) => textCache.head(qc, head))
    .catch((err: unknown) => log.error('Could not save the page shown', err))
    .finally(() => {
      const next = pendingLastPage.get(id) ?? null;
      pendingLastPage.delete(id);
      if (next !== null && next !== pageId) saveLastPage(qc, id, next);
    });
}

/** Put a Text in the Reader at `pageId` (default: where it was left) and go read it. */
export function showText(qc: QueryClient, text: Text, pageId?: string) {
  textCache.put(qc, text);
  const page = text.pages[currentPageIndex(text, pageId ?? null)];
  useReaderStore.getState().openText(text.id, text.kind, page?.id ?? null);
  if (page && page.id !== text.lastPageId) saveLastPage(qc, text.id, page.id);
  useRouter.getState().navigate('/reader/read');
}

/** Show another page of the open Text. Free. */
export function goToPage(qc: QueryClient, id: string, pageId: string) {
  useReaderStore.getState().setPage(pageId);
  saveLastPage(qc, id, pageId);
}
