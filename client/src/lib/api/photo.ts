import type {
  PhotoGenerateEvent,
  PhotoExtractResponse,
  PhotoClozeTranscribeResponse,
  PhotoClozeExtractResponse,
  VocabPair,
  PlannedCallsResponse,
} from 'shared';
import { fetchJson, postForm, streamSSE } from './core';

// Photo API
export const photoApi = {
  extract: async (
    blob: Blob,
    deck: string,
    instructions?: string
  ): Promise<PhotoExtractResponse> => {
    const formData = new FormData();
    formData.append('image', blob, 'photo.jpg');
    formData.append('deck', deck);
    if (instructions) formData.append('instructions', instructions);
    return postForm<PhotoExtractResponse>('/photo/extract', formData);
  },

  /** `confirmedCalls`: the estimate the user agreed to (the server refuses bulk jobs without it). */
  generate: (pairs: VocabPair[], deck: string, signal?: AbortSignal, confirmedCalls?: number) =>
    streamSSE<PhotoGenerateEvent>('/photo/generate', { pairs, deck, confirmedCalls }, signal),

  /** AI calls generating these pairs will make (no AI call itself). */
  estimateGenerate: (pairs: VocabPair[], deck: string) =>
    fetchJson<PlannedCallsResponse>('/photo/generate', {
      method: 'POST',
      body: JSON.stringify({ pairs, deck, estimateOnly: true }),
    }),

  clozeTranscribe: async (blob: Blob): Promise<PhotoClozeTranscribeResponse> => {
    const formData = new FormData();
    formData.append('image', blob, 'photo.jpg');
    return postForm<PhotoClozeTranscribeResponse>('/photo/cloze-transcribe', formData);
  },

  clozeExtract: (transcription: string, deck?: string) =>
    fetchJson<PhotoClozeExtractResponse>('/photo/cloze-extract', {
      method: 'POST',
      body: JSON.stringify({ transcription, deck }),
    }),

  listExamples: () =>
    fetchJson<{ examples: string[] }>('/photo/examples').catch(() => ({
      examples: [] as string[],
    })),

  getExample: (filename: string) =>
    fetchJson<{ imageBase64: string; mimeType: string; filename: string }>(
      `/photo/examples/${encodeURIComponent(filename)}`
    ),
};
