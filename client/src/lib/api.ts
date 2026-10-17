import type {
  Settings,
  UsageSummary,
  AnkiNote,
  CreateNoteRequest,
  RelemmatizeRequest,
  RelemmatizeResponse,
  ChatStreamEvent,
  PhotoGenerateEvent,
  PdfExtractEvent,
  CircuitNotice,
  SessionState,
  SessionCard,
  PendingCard,
  PlatformInfo,
  PhotoExtractResponse,
  PhotoClozeTranscribeResponse,
  PhotoClozeExtractResponse,
  VocabPair,
  NoteTypeIssue,
  PdfScoutRequest,
  PdfScoutResponse,
  PdfExtractRequest,
  TtsVoiceInfo,
  TranslatePassageRequest,
  TranslatePassageResponse,
  LemmatizeBatchRequest,
  LemmatizeBatchResponse,
  ComprehensibilityRequest,
  ComprehensibilityEvent,
  CircuitStatus,
  UsageRange,
  UsageSeriesResponse,
  ApiTokenResponse,
  PlannedCallsResponse,
} from 'shared';
import { verifyNoteAt } from './noteVerification';
export type { TtsVoiceInfo };

const API_BASE = '/api';

/**
 * Fired after calls that may have spent on the server without streaming usage to
 * the client (card audio on note creation, TTS speak). The usage store refetches
 * its totals; it is a plain local GET, never an AI call.
 */
export const USAGE_CHANGED_EVENT = 'anki-defs:usage-changed';
const notifyUsageChanged = () => window.dispatchEvent(new Event(USAGE_CHANGED_EVENT));

/** A non-OK HTTP response. `message` is the server's `{error}` verbatim; `body` is the parsed JSON (or null). */
export class ApiError extends Error {
  status: number;
  body: unknown;
  constructor(status: number, body: unknown, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.body = body;
  }
}

/** Did the server reject this device (missing/invalid API token)? */
export function isUnauthorizedError(err: unknown): boolean {
  return err instanceof ApiError && err.status === 401;
}

/** Is `value` the payload of `AICircuitTripped.to_notice()`? */
function isCircuitNotice(value: unknown): value is CircuitNotice {
  return (
    typeof value === 'object' &&
    value !== null &&
    typeof (value as CircuitNotice).title === 'string' &&
    Array.isArray((value as CircuitNotice).advice)
  );
}

/** The breaker notice carried by a 429 `ApiError` (`{error, notice}`), else null. */
export function circuitNoticeFrom(err: unknown): CircuitNotice | null {
  if (!(err instanceof ApiError) || err.status !== 429) return null;
  const notice = (err.body as { notice?: unknown } | null)?.notice;
  return isCircuitNotice(notice) ? notice : null;
}

// The breaker banner (App) registers here so a trip seen by ANY call - a 429
// or a `circuit_open` stream event - refreshes it from one place. Never retries.
let circuitTripListener: ((notice: CircuitNotice) => void) | null = null;

export function setCircuitTripListener(listener: ((notice: CircuitNotice) => void) | null) {
  circuitTripListener = listener;
}

/** Throw an ApiError carrying the server's `{error}` message verbatim (e.g. 400 capability notices). */
async function throwHttpError(response: Response): Promise<never> {
  const body: unknown = await response.json().catch(() => null);
  const serverMessage = (body as { error?: unknown } | null)?.error;
  const message =
    typeof serverMessage === 'string' && serverMessage
      ? serverMessage
      : `Request failed (${response.status})`;
  const err = new ApiError(response.status, body, message);
  const notice = circuitNoticeFrom(err);
  if (notice) circuitTripListener?.(notice);
  throw err;
}

async function* streamSSE<E extends { type: string }>(
  url: string,
  body: unknown,
  signal?: AbortSignal
): AsyncGenerator<E, void, unknown> {
  const response = await fetch(`${API_BASE}${url}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  });

  if (!response.ok) await throwHttpError(response);

  const reader = response.body?.getReader();
  if (!reader) {
    throw new Error('No response body');
  }

  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split('\n');
    buffer = lines.pop() || '';

    for (const line of lines) {
      if (line.startsWith('data: ')) {
        const data = line.slice(6);
        if (data === '[DONE]') return;
        try {
          const event = JSON.parse(data) as E;
          if (event.type === 'circuit_open') {
            circuitTripListener?.((event as unknown as { data: CircuitNotice }).data);
          }
          yield event;
        } catch {
          if (import.meta.env.DEV) console.debug('[API] Failed to parse SSE event:', data);
        }
      }
    }
  }
}

export interface MigrationInfo {
  modelName: string;
  newFields: string[];
}

export class MigrationRequiredError extends Error {
  migrations: MigrationInfo[];
  constructor(migrations: MigrationInfo[]) {
    super('Note type migration required');
    this.name = 'MigrationRequiredError';
    this.migrations = migrations;
  }
}

async function fetchJson<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${url}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...options?.headers,
    },
  });

  if (!response.ok) await throwHttpError(response);

  return response.json();
}

// Platform API
export const platformApi = {
  get: () => fetchJson<PlatformInfo>('/platform'),
};

// Settings API
export const settingsApi = {
  get: () => fetchJson<Settings>('/settings'),
  update: (settings: Partial<Settings>) =>
    fetchJson<Settings>('/settings', {
      method: 'PUT',
      body: JSON.stringify(settings),
    }),
};

// API token management (the server answers loopback peers only; others get a 403)
export const authApi = {
  getToken: () => fetchJson<ApiTokenResponse>('/auth/token'),
  setToken: (body: { token: string } | { rotate: true }) =>
    fetchJson<ApiTokenResponse>('/auth/token', { method: 'POST', body: JSON.stringify(body) }),
};

export const ttsApi = {
  check: (params?: { provider?: string; language?: string }) => {
    const qs = new URLSearchParams();
    if (params?.provider) qs.set('provider', params.provider);
    if (params?.language) qs.set('language', params.language);
    const query = qs.toString();
    return fetchJson<{ available: boolean; error?: string; voiceCount?: number }>(
      `/tts/check${query ? `?${query}` : ''}`
    );
  },
  getProviders: () => fetchJson<{ providers: TtsProviderInfo[] }>('/tts/providers'),
  /** Server-generated (paid, cached) audio for one clip. Call only from an explicit click; never retried. */
  speak: async (body: {
    text: string;
    language: string;
    seedText: string;
    /** Settings voice preview: this exact voice instead of the note's seeded pick. */
    voice?: string;
  }): Promise<Blob> => {
    const response = await fetch(`${API_BASE}/tts/speak`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    if (!response.ok) await throwHttpError(response);
    notifyUsageChanged();
    return response.blob();
  },
  /** Voices a provider offers for `locale`; `model` (OpenRouter) lists the draft model's voices. */
  getVoices: (provider: string, locale: string, model?: string) => {
    const qs = new URLSearchParams({ provider, locale });
    if (model) qs.set('model', model);
    return fetchJson<{ voices: TtsVoiceInfo[] }>(`/tts/voices?${qs.toString()}`);
  },
};

export interface TtsProviderConfigField {
  key: string;
  label: string;
  type: 'string' | 'url' | 'secret' | 'select';
  placeholder?: string;
  options?: string[];
  optionLabels?: Record<string, string>;
  required?: boolean;
  help?: string;
}

export interface TtsProviderInfo {
  id: string;
  displayName: string;
  supportedLanguages: string[] | '*';
  requiresNetwork: boolean;
  available: boolean;
  configSchema: TtsProviderConfigField[];
}

// Anki API
export const ankiApi = {
  getDecks: () => fetchJson<{ decks: string[] }>('/anki/decks').then((r) => r.decks),
  search: (query: string) =>
    fetchJson<{ notes: AnkiNote[] }>('/anki/search', {
      method: 'POST',
      body: JSON.stringify({ query }),
    }).then((r) => r.notes),
  createNote: async (note: CreateNoteRequest) => {
    const resp = await fetch(`${API_BASE}/anki/notes`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(note),
    });
    if (resp.status === 409) {
      const data = await resp.clone().json();
      if (data.migrationRequired) {
        throw new MigrationRequiredError(data.migrations);
      }
    }
    if (!resp.ok) await throwHttpError(resp);
    notifyUsageChanged();
    return resp.json() as Promise<{ noteId: number; modelName: string }>;
  },
  verifyNote: (id: number, signal?: AbortSignal) =>
    verifyNoteAt(`${API_BASE}/anki/notes/${id}`, signal),
  deleteNote: (id: number) =>
    fetchJson<{ success: boolean }>(`/anki/notes/${id}`, { method: 'DELETE' }),
  getStatus: () => fetchJson<{ connected: boolean }>('/anki/status').then((r) => r.connected),
  sync: () => fetchJson<{ success: boolean }>('/anki/sync', { method: 'POST' }),
  comprehensibility: (req: ComprehensibilityRequest, signal?: AbortSignal) =>
    streamSSE<ComprehensibilityEvent>('/anki/comprehensibility', req, signal),
  checkHealth: () => fetchJson<{ issues: NoteTypeIssue[] }>('/anki/health-check'),
  updateTemplates: (
    modelName: string,
    templates?: Record<string, { front: string; back: string }>,
    css?: string
  ) =>
    fetchJson<{ modelName: string; version: number; updated: boolean }>('/anki/update-templates', {
      method: 'POST',
      body: JSON.stringify({ modelName, ...(templates && { templates }), ...(css && { css }) }),
    }),
  mergeTemplates: (current: string, proposed: string) =>
    fetchJson<{ merged: string }>('/anki/merge-templates', {
      method: 'POST',
      body: JSON.stringify({ current, proposed }),
    }),
};

// Chat API
export const chatApi = {
  generateDistractors: (request: { word: string; sentence: string; definition: string }) =>
    fetchJson<{ distractors: { word: string; definition: string }[] }>('/chat/distractors', {
      method: 'POST',
      body: JSON.stringify(request),
    }),

  relemmatize: (request: RelemmatizeRequest) =>
    fetchJson<RelemmatizeResponse>('/chat/relemmatize', {
      method: 'POST',
      body: JSON.stringify(request),
    }),

  lemmatizeBatch: (req: LemmatizeBatchRequest, signal?: AbortSignal) =>
    fetchJson<LemmatizeBatchResponse>('/chat/lemmatize-batch', {
      method: 'POST',
      body: JSON.stringify(req),
      signal,
    }),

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
    fetchJson<TranslatePassageResponse>('/translate/passage', {
      method: 'POST',
      body: JSON.stringify(req),
      signal,
    }),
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

// Language API
export const languageApi = {
  getLanguages: () =>
    fetchJson<{
      languages: Array<{ code: string; name: string; nativeName: string; script?: string }>;
    }>('/anki/languages').then((r) => r.languages),
};

// Session API
export const sessionApi = {
  getState: () => fetchJson<SessionState>('/session'),

  addCard: (card: SessionCard) =>
    fetchJson<{ success: boolean }>('/session/cards', {
      method: 'POST',
      body: JSON.stringify(card),
    }),

  removeCard: (id: string) =>
    fetchJson<{ success: boolean }>(`/session/cards/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    }),

  addPending: (card: PendingCard) =>
    fetchJson<{ success: boolean }>('/session/pending', {
      method: 'POST',
      body: JSON.stringify(card),
    }),

  removePending: (id: string) =>
    fetchJson<{ success: boolean }>(`/session/pending/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    }),

  promotePending: (id: string, noteId: number) =>
    fetchJson<{ success: boolean; card: SessionCard }>(
      `/session/pending/${encodeURIComponent(id)}/promote`,
      {
        method: 'POST',
        body: JSON.stringify({ noteId }),
      }
    ),

  clear: () =>
    fetchJson<{ success: boolean }>('/session/clear', {
      method: 'POST',
    }),

  getUsage: () => fetchJson<UsageSummary>('/session/usage'),

  resetUsage: () =>
    fetchJson<{ success: boolean }>('/session/usage/reset', {
      method: 'POST',
    }),

  getHistory: (params: { q?: string; limit?: number; offset?: number }) => {
    const searchParams = new URLSearchParams();
    if (params.q) searchParams.set('q', params.q);
    if (params.limit) searchParams.set('limit', String(params.limit));
    if (params.offset) searchParams.set('offset', String(params.offset));
    const qs = searchParams.toString();
    return fetchJson<{ items: SessionCard[]; total: number }>(
      `/session/history${qs ? `?${qs}` : ''}`
    );
  },
};

// Cost circuit breaker + usage dashboard
export const costApi = {
  getCircuit: () => fetchJson<CircuitStatus>('/ai/circuit'),

  resetCircuit: () =>
    fetchJson<{ ok: boolean; status: CircuitStatus }>('/ai/circuit/reset', {
      method: 'POST',
    }),

  getUsageSeries: (range: UsageRange) =>
    fetchJson<UsageSeriesResponse>(`/usage/series?range=${range}`),
};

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

  generate: (pairs: VocabPair[], deck: string, signal?: AbortSignal) =>
    streamSSE<PhotoGenerateEvent>('/photo/generate', { pairs, deck }, signal),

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

// PDF API
export const pdfApi = {
  scout: (req: PdfScoutRequest, signal?: AbortSignal) =>
    fetchJson<PdfScoutResponse>('/pdf/scout', {
      method: 'POST',
      body: JSON.stringify(req),
      signal,
    }),

  extract: (req: PdfExtractRequest, signal?: AbortSignal) =>
    streamSSE<PdfExtractEvent>('/pdf/extract', req, signal),

  /** AI calls extracting this section will make (no AI call itself). */
  estimateExtract: (req: PdfExtractRequest, signal?: AbortSignal) =>
    fetchJson<PlannedCallsResponse>('/pdf/extract', {
      method: 'POST',
      body: JSON.stringify({ ...req, estimateOnly: true }),
      signal,
    }),
};
