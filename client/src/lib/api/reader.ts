import type { ReaderPdfPagesResponse, ReaderTranscribeResponse } from 'shared';
import { fetchJson, postForm } from './core';

export const readerApi = {
  /**
   * One paid vision call. Call only from an explicit click; never retried. With `pdf`, the
   * server saves the text per PDF hash, page and language and returns a saved page free.
   */
  transcribe: (blob: Blob, deck: string, pdf?: { hash: string; page: number }) => {
    const formData = new FormData();
    formData.append('image', blob, 'page.jpg');
    formData.append('deck', deck);
    if (pdf) {
      formData.append('pdfHash', pdf.hash);
      formData.append('page', String(pdf.page));
    }
    return postForm<ReaderTranscribeResponse>('/reader/transcribe', formData);
  },

  /** Free: the pages of one PDF already transcribed in the deck's language. */
  pdfPages: (hash: string, deck: string) =>
    fetchJson<ReaderPdfPagesResponse>(
      `/reader/pdf-pages?hash=${encodeURIComponent(hash)}&deck=${encodeURIComponent(deck)}`
    ),
};
