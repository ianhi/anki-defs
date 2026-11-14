import type {
  CreatePasteRequest,
  StoryRequest,
  StoryStreamEvent,
  TextResponse,
  TextSummary,
  TextsListResponse,
  TextWithPages,
  TranscribeAllEstimate,
  TranscribeAllEvent,
  TranscribePageResponse,
  UpdateTextRequest,
} from 'shared';
import { API_BASE, fetchJson, postForm, streamForm, streamSSE, throwHttpError } from './core';

export const TEXTS_QUERY_KEY = ['reader', 'texts'] as const;
export const textQueryKey = (id: string) => ['reader', 'text', id] as const;

const url = (id: string, rest = '') => `/reader/texts/${encodeURIComponent(id)}${rest}`;

/** The Reader's one saved thing (pasted text, photo, PDF, story) and its library. */
export const textsApi = {
  /** Free local read of the library. */
  list: (): Promise<TextSummary[]> =>
    fetchJson<TextsListResponse>('/reader/texts').then((r) => r.texts),
  get: (id: string): Promise<TextWithPages> => fetchJson<TextResponse>(url(id)).then((r) => r.text),
  delete: (id: string) => fetchJson<unknown>(url(id), { method: 'DELETE' }),
  /** Title, the page shown, or (pasted/photographed text) the content. Free. */
  update: (id: string, body: UpdateTextRequest): Promise<TextWithPages> =>
    fetchJson<TextResponse>(url(id), { method: 'PATCH', body: JSON.stringify(body) }).then(
      (r) => r.text
    ),

  /** Free. */
  createPaste: (language: string, content: string): Promise<TextWithPages> => {
    const body: CreatePasteRequest = { source: 'paste', language, content };
    return fetchJson<TextResponse>('/reader/texts', {
      method: 'POST',
      body: JSON.stringify(body),
    }).then((r) => r.text);
  },
  /** ONE paid vision call. Call only from an explicit click; never retried. */
  createPhoto: (blob: Blob, language: string): Promise<TextWithPages> => {
    const form = new FormData();
    form.append('source', 'photo');
    form.append('language', language);
    form.append('image', blob, 'page.jpg');
    return postForm<TextResponse>('/reader/texts', form).then((r) => r.text);
  },
  /** Free. `pages` holds each page's embedded text, null for none. The same file in the same
   *  language returns its existing Text. */
  createPdf: (
    file: File,
    language: string,
    pages: Array<string | null>,
    textLayer: boolean
  ): Promise<TextWithPages> => {
    const form = new FormData();
    form.append('source', 'pdf');
    form.append('language', language);
    form.append('file', file, file.name);
    form.append('fileName', file.name);
    form.append('pages', JSON.stringify(pages));
    form.append('textLayer', String(textLayer));
    return postForm<TextResponse>('/reader/texts', form).then((r) => r.text);
  },
  /** Free: the PDF kept for a Text. */
  file: async (id: string): Promise<Blob> => {
    const response = await fetch(`${API_BASE}${url(id, '/file')}`);
    if (!response.ok) await throwHttpError(response);
    return response.blob();
  },

  /** ONE paid vision call for one unread page; a page already read costs nothing. Call only
   *  from an explicit click; never retried. */
  transcribePage: (id: string, index: number, blob: Blob) => {
    const form = new FormData();
    form.append('image', blob, 'page.jpg');
    return postForm<TranscribePageResponse>(url(id, `/pages/${index}/transcribe`), form);
  },
  /** Free: how many AI calls "Read all" will make (the Text's unread pages). */
  estimateTranscribeAll: (id: string): Promise<number> => {
    const form = new FormData();
    form.append('estimateOnly', 'true');
    return postForm<TranscribeAllEstimate>(url(id, '/transcribe-all'), form).then(
      (r) => r.plannedCalls
    );
  },
  /** One paid call per image, for pages still unread. `confirmedCalls` is the total the user
   *  agreed to. A long text goes in batches (see `lib/transcribeAll.ts`); never retried. */
  transcribeAll: (
    id: string,
    images: Array<{ index: number; blob: Blob }>,
    confirmedCalls: number,
    signal?: AbortSignal
  ) => {
    const form = new FormData();
    form.append('confirmedCalls', String(confirmedCalls));
    for (const { index, blob } of images) form.append(`page-${index}`, blob, `page-${index}.jpg`);
    return streamForm<TranscribeAllEvent>(url(id, '/transcribe-all'), form, signal);
  },

  /** One paid AI call. Call only from an explicit click; never retried. */
  writeStory: (body: StoryRequest, signal?: AbortSignal) =>
    streamSSE<StoryStreamEvent>('/reader/story', body, signal),
};
