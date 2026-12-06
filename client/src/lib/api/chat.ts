import type {
  RelemmatizeRequest,
  RelemmatizeResponse,
  ShortenSentenceRequest,
  ShortenSentenceResponse,
  ChatStreamEvent,
  TranslatePassageRequest,
  TranslatePassageResponse,
} from 'shared';
import { fetchJson, paidRequest, streamSSE } from './core';

// Chat API
export const chatApi = {
  generateDistractors: (request: { word: string; sentence: string; definition: string }) =>
    paidRequest(
      fetchJson<{ distractors: { word: string; definition: string }[] }>('/chat/distractors', {
        method: 'POST',
        body: JSON.stringify(request),
      })
    ),

  relemmatize: (request: RelemmatizeRequest) =>
    paidRequest(
      fetchJson<RelemmatizeResponse>('/chat/relemmatize', {
        method: 'POST',
        body: JSON.stringify(request),
      })
    ),

  /** One paid call; only ever from a tap. */
  shorten: (request: ShortenSentenceRequest) =>
    paidRequest(
      fetchJson<ShortenSentenceResponse>('/chat/shorten', {
        method: 'POST',
        body: JSON.stringify(request),
      })
    ),

  stream: (
    message: string,
    deck?: string,
    highlightedWords?: string[],
    userContext?: string,
    mode?: 'english-to-target',
    signal?: AbortSignal
  ) =>
    streamSSE<ChatStreamEvent>(
      '/chat/stream',
      { newMessage: message, deck, highlightedWords, userContext, mode },
      signal
    ),
};

// Translation API
export const translateApi = {
  passage: (req: TranslatePassageRequest, signal?: AbortSignal) =>
    paidRequest(
      fetchJson<TranslatePassageResponse>('/translate/passage', {
        method: 'POST',
        body: JSON.stringify(req),
        signal,
      })
    ),
};

// Prompt preview (dev-only PromptPreview page; builds a prompt, makes no AI call)
export interface PromptPreviewResult {
  mode: string;
  systemPrompt: string;
  userMessage: string;
}

export const promptApi = {
  preview: (body: { newMessage: string; highlightedWords?: string[]; mode?: string }) =>
    fetchJson<PromptPreviewResult>('/prompts/preview', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
};
