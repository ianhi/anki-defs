import type { QueryClient } from '@tanstack/react-query';
import type { TextWithPages } from 'shared';
import { TEXTS_QUERY_KEY, textQueryKey, textsApi } from '@/lib/api/texts';
import { createLogger } from '@/lib/logger';
import { useRouter } from '@/lib/router';
import { useReaderStore } from './readerStore';

const log = createLogger('Reader');

/** Remember the page shown so reopening resumes there (free; a failure is only logged). */
function savePosition(qc: QueryClient, id: string, page: number) {
  textsApi
    .update(id, { position: page })
    .then(() => qc.invalidateQueries({ queryKey: TEXTS_QUERY_KEY }))
    .catch((err: unknown) => log.error('Could not save the page position', err));
}

/** Put a Text in the Reader at `page` (default: where it was left) and go read it. */
export function showText(qc: QueryClient, text: TextWithPages, page = text.position) {
  qc.setQueryData(textQueryKey(text.id), text);
  void qc.invalidateQueries({ queryKey: TEXTS_QUERY_KEY });
  useReaderStore.getState().openText(text.id, text.source, page);
  if (page !== text.position) savePosition(qc, text.id, page);
  useRouter.getState().navigate('/reader/read');
}

/** Show another page of the open Text. Free. */
export function goToPage(qc: QueryClient, id: string, page: number) {
  useReaderStore.getState().setPage(page);
  savePosition(qc, id, page);
}
