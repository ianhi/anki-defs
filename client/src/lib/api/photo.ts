import type {
  PhotoGenerateEvent,
  PhotoExtractResponse,
  PhotoClozeTranscribeResponse,
  PhotoClozeExtractResponse,
  VocabPair,
  PlannedCallsResponse,
} from 'shared';
import { API_BASE, fetchJson, streamSSE, throwHttpError } from './core';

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
    const response = await fetch(`${API_BASE}/photo/extract`, {
      method: 'POST',
      body: formData,
    });
    if (!response.ok) await throwHttpError(response);
    return response.json();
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
    const response = await fetch(`${API_BASE}/photo/cloze-transcribe`, {
      method: 'POST',
      body: formData,
    });
    if (!response.ok) await throwHttpError(response);
    return response.json();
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
