import type { CircuitNotice } from 'shared';

export const API_BASE = '/api';

/**
 * Fired when a request that may have spent on the server settles: the end of
 * any SSE stream (every SSE route is paid, and one that errors or aborts may
 * still have spent) and every `paidRequest` (note creation with its card audio,
 * TTS speak, the non-streaming AI routes). The usage store refetches its
 * totals; that is a plain local GET, never an AI call.
 */
export const USAGE_CHANGED_EVENT = 'anki-defs:usage-changed';
export const notifyUsageChanged = () => window.dispatchEvent(new Event(USAGE_CHANGED_EVENT));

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

/** Parse an error body: JSON `{error}`, or an SSE route's pre-stream `data: {type:"error"}` line. */
function parseErrorBody(text: string): { body: unknown; message: unknown } {
  try {
    const body: unknown = JSON.parse(text);
    return { body, message: (body as { error?: unknown } | null)?.error };
  } catch {
    for (const line of text.split('\n')) {
      if (!line.startsWith('data: ')) continue;
      try {
        const event = JSON.parse(line.slice(6)) as { type?: unknown; data?: unknown };
        if (event.type === 'error') return { body: event, message: event.data };
      } catch {
        // not JSON; keep looking
      }
    }
    return { body: null, message: undefined };
  }
}

/** Throw an ApiError carrying the server's error message verbatim (e.g. 400 capability notices). */
export async function throwHttpError(response: Response): Promise<never> {
  const text = await response.text().catch(() => '');
  const { body, message: serverMessage } = parseErrorBody(text);
  const message =
    typeof serverMessage === 'string' && serverMessage
      ? serverMessage
      : `Request failed (${response.status})`;
  const err = new ApiError(response.status, body, message);
  const notice = circuitNoticeFrom(err);
  if (notice) circuitTripListener?.(notice);
  throw err;
}

export async function* streamSSE<E extends { type: string }>(
  url: string,
  body: unknown,
  signal?: AbortSignal
): AsyncGenerator<E, void, unknown> {
  try {
    const response = await fetch(`${API_BASE}${url}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal,
    });
    yield* readEvents<E>(response);
  } finally {
    // Every SSE route is paid, and a stream that ends early may still have
    // spent on the server, so the usage totals refetch whenever one ends.
    notifyUsageChanged();
  }
}

async function* readEvents<E extends { type: string }>(
  response: Response
): AsyncGenerator<E, void, unknown> {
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

export async function fetchJson<T>(url: string, options?: RequestInit): Promise<T> {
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

/** POST multipart form data (the browser sets the boundary header); errors go through `throwHttpError`. */
export async function postForm<T>(
  url: string,
  body: FormData,
  method: 'POST' | 'PUT' = 'POST'
): Promise<T> {
  const response = await fetch(`${API_BASE}${url}`, { method, body });
  if (!response.ok) await throwHttpError(response);
  return response.json();
}

/**
 * A paid non-stream request: the route reaches the AI gateway, the lemma index
 * or TTS synthesis on the server (`fetchJson`, `postForm` and raw `fetch`
 * promises all work). The usage store refetches its totals when the request
 * settles, success or failure — a failed request may still have spent.
 * Estimate-only and planned-calls requests are free and must not go through
 * this.
 */
export async function paidRequest<T>(request: Promise<T>): Promise<T> {
  try {
    return await request;
  } finally {
    notifyUsageChanged();
  }
}
