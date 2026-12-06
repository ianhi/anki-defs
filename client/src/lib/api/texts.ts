import type {
  AddPagesRequest,
  AddPagesResponse,
  CreatePasteRequest,
  MarkResponse,
  PageAfter,
  PageResponse,
  SavePageTranslationRequest,
  PutMarkRequest,
  ReadPagesEvent,
  ReadPagesRequest,
  RecordingKind,
  RecordingResponse,
  StoryRequest,
  StoryStreamEvent,
  Text,
  TextHead,
  TextHeadResponse,
  TextPage,
  TextResponse,
  TextSummary,
  TitleSuggestionResponse,
  TextsListResponse,
  UpdatePageRequest,
  UpdateRecordingRequest,
  UpdateTextRequest,
  WordMark,
  WordMarkState,
  Recording,
} from 'shared';
import { API_BASE, fetchJson, paidRequest, postForm, streamSSE, throwHttpError } from './core';

export const TEXTS_QUERY_KEY = ['reader', 'texts'] as const;
export const textQueryKey = (id: string) => ['reader', 'text', id] as const;

const url = (id: string, rest = '') => `/reader/texts/${encodeURIComponent(id)}${rest}`;
const pageUrl = (id: string, pageId: string, rest = '') =>
  url(id, `/pages/${encodeURIComponent(pageId)}${rest}`);
const recordingUrl = (id: string, recId: string) =>
  url(id, `/recordings/${encodeURIComponent(recId)}`);

const json = (method: string, body: unknown): RequestInit => ({
  method,
  body: JSON.stringify(body),
});

function photoForm(blobs: Blob[]): FormData {
  const form = new FormData();
  blobs.forEach((blob, i) => form.append('image', blob, `page-${i + 1}.jpg`));
  return form;
}

/**
 * The Reader's one saved thing and its library. Everything here is free except `readPages`
 * (one paid vision call per unread photo page) and `writeStory` (one paid call).
 */
export const textsApi = {
  list: (): Promise<TextSummary[]> =>
    fetchJson<TextsListResponse>('/reader/texts').then((r) => r.texts),
  /** The whole Text; every change below answers with only what it changed. */
  get: (id: string): Promise<Text> => fetchJson<TextResponse>(url(id)).then((r) => r.text),
  delete: (id: string) => fetchJson<unknown>(url(id), { method: 'DELETE' }),
  update: (id: string, body: UpdateTextRequest): Promise<TextHead> =>
    fetchJson<TextHeadResponse>(url(id), json('PATCH', body)).then((r) => r.text),

  createPaste: (language: string, content: string): Promise<Text> => {
    const body: CreatePasteRequest = { kind: 'notes', language, content };
    return fetchJson<TextResponse>('/reader/texts', json('POST', body)).then((r) => r.text);
  },
  /** A new Text of unread photo pages (no AI call; `readPages` reads them). */
  createPhotos: (language: string, blobs: Blob[]): Promise<Text> => {
    const form = photoForm(blobs);
    form.append('kind', 'notes');
    form.append('language', language);
    return postForm<TextResponse>('/reader/texts', form).then((r) => r.text);
  },
  /** The same file in the same language returns its existing Text. */
  createPdf: (
    file: File,
    language: string,
    pages: Array<string | null>,
    textLayer: boolean
  ): Promise<Text> => {
    const form = new FormData();
    form.append('kind', 'pdf');
    form.append('language', language);
    form.append('file', file, file.name);
    form.append('fileName', file.name);
    form.append('pages', JSON.stringify(pages));
    form.append('textLayer', String(textLayer));
    return postForm<TextResponse>('/reader/texts', form).then((r) => r.text);
  },
  /** The PDF kept for a Text. */
  file: async (id: string): Promise<Blob> => {
    const response = await fetch(`${API_BASE}${url(id, '/file')}`);
    if (!response.ok) await throwHttpError(response);
    return response.blob();
  },

  addPastedPages: (id: string, contents: string[], after?: PageAfter): Promise<TextPage[]> =>
    fetchJson<AddPagesResponse>(
      url(id, '/pages'),
      json(
        'POST',
        (after === undefined ? { contents } : { contents, after }) satisfies AddPagesRequest
      )
    ).then((r) => r.pages),
  /** Unread photo pages (no AI call). */
  addPhotoPages: (id: string, blobs: Blob[], after?: PageAfter): Promise<TextPage[]> => {
    const form = photoForm(blobs);
    if (after !== undefined) form.append('after', after ?? '');
    return postForm<AddPagesResponse>(url(id, '/pages'), form).then((r) => r.pages);
  },
  updatePage: (id: string, pageId: string, body: UpdatePageRequest): Promise<TextPage> =>
    fetchJson<PageResponse>(pageUrl(id, pageId), json('PATCH', body)).then((r) => r.page),
  deletePage: (id: string, pageId: string) =>
    fetchJson<unknown>(pageUrl(id, pageId), { method: 'DELETE' }),
  /** Keep a page's English on the server (free; the paid call is `translateApi.passage`). */
  putPageTranslation: (
    id: string,
    pageId: string,
    body: SavePageTranslationRequest
  ): Promise<TextPage> =>
    fetchJson<PageResponse>(pageUrl(id, pageId, '/translation'), json('PUT', body)).then(
      (r) => r.page
    ),
  /** The page photo's URL (for an <img>); `revision` busts the cache after a retake. */
  pageImageUrl: (id: string, page: TextPage) =>
    `${API_BASE}${pageUrl(id, page.id, '/image')}?r=${page.revision}`,
  /** Replace a page's photo: a retake (the page becomes unread), or a rendered PDF scan page. */
  putPageImage: (id: string, pageId: string, blob: Blob): Promise<TextPage> => {
    const form = new FormData();
    form.append('image', blob, 'page.jpg');
    return postForm<PageResponse>(pageUrl(id, pageId, '/image'), form, 'PUT').then((r) => r.page);
  },

  /** One paid vision call per unread photo page. Call only from an explicit tap; above
   *  CONFIRM_ABOVE_CALLS pass the count the user agreed to. Never retried. */
  readPages: (id: string, body: ReadPagesRequest, signal?: AbortSignal) =>
    streamSSE<ReadPagesEvent>(url(id, '/read'), body, signal),

  /** ONE paid call on the cheap model, from a tap: a title for the Text (not saved; `update`
   *  saves the one the user keeps). Never retried. */
  suggestTitle: (id: string): Promise<string> =>
    paidRequest(
      fetchJson<TitleSuggestionResponse>(url(id, '/title-suggestion'), json('POST', {})).then(
        (r) => r.title
      )
    ),

  putMark: (id: string, surface: string, state: WordMarkState): Promise<WordMark> => {
    const body: PutMarkRequest = { surface, state };
    return fetchJson<MarkResponse>(url(id, '/marks'), json('PUT', body)).then((r) => r.mark);
  },

  addRecording: (
    id: string,
    audio: Blob,
    meta: {
      kind: Exclude<RecordingKind, 'tts'>;
      label?: string;
      durationMs: number;
      pageIds: string[];
    }
  ): Promise<Recording> => {
    const form = new FormData();
    form.append('audio', audio, 'recording');
    form.append('kind', meta.kind);
    if (meta.label) form.append('label', meta.label);
    form.append('durationMs', String(Math.round(meta.durationMs)));
    form.append('pageIds', JSON.stringify(meta.pageIds));
    return postForm<RecordingResponse>(url(id, '/recordings'), form).then((r) => r.recording);
  },
  recordingUrl: (id: string, recId: string) => `${API_BASE}${recordingUrl(id, recId)}`,
  updateRecording: (id: string, recId: string, body: UpdateRecordingRequest) =>
    fetchJson<RecordingResponse>(recordingUrl(id, recId), json('PATCH', body)).then(
      (r) => r.recording
    ),
  deleteRecording: (id: string, recId: string) =>
    fetchJson<unknown>(recordingUrl(id, recId), { method: 'DELETE' }),

  /** One paid AI call. Call only from an explicit click; never retried. */
  writeStory: (body: StoryRequest, signal?: AbortSignal) =>
    streamSSE<StoryStreamEvent>('/reader/story', body, signal),
};
