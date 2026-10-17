import type { ReaderTranscribeResponse } from 'shared';
import { postForm } from './core';

export const readerApi = {
  /** One paid vision call. Call only from an explicit click; never retried. */
  transcribe: (blob: Blob, deck: string) => {
    const formData = new FormData();
    formData.append('image', blob, 'page.jpg');
    formData.append('deck', deck);
    return postForm<ReaderTranscribeResponse>('/reader/transcribe', formData);
  },
};
