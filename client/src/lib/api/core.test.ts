// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { CircuitNotice } from 'shared';
import {
  ApiError,
  USAGE_CHANGED_EVENT,
  circuitNoticeFrom,
  setCircuitTripListener,
  throwHttpError,
} from './core';
import { chatApi, promptApi, translateApi } from './chat';

const notice: CircuitNotice = {
  title: 'AI requests paused',
  message: 'Too many requests.',
  advice: ['Reset the breaker.'],
  severity: 'critical',
  retryAfter: null,
  latched: true,
  window: 'long',
};

function mockFetch(response: Response) {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response));
}

afterEach(() => {
  setCircuitTripListener(null);
  vi.unstubAllGlobals();
});

describe('breaker trips', () => {
  it('a 429 with a notice body reaches the listener and the caller as a notice', async () => {
    const listener = vi.fn();
    setCircuitTripListener(listener);
    mockFetch(Response.json({ error: notice.message, notice }, { status: 429 }));

    const err = await translateApi.passage({ sentences: ['x'] }).catch((e: unknown) => e);

    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).status).toBe(429);
    expect(circuitNoticeFrom(err)).toEqual(notice);
    expect(listener).toHaveBeenCalledExactlyOnceWith(notice);
  });

  it('a circuit_open stream event reaches the listener and is still yielded', async () => {
    const listener = vi.fn();
    setCircuitTripListener(listener);
    const sse = `data: ${JSON.stringify({ type: 'circuit_open', data: notice })}\n\n`;
    mockFetch(new Response(sse));

    const events = [];
    for await (const event of chatApi.stream('word')) events.push(event);

    expect(events).toEqual([{ type: 'circuit_open', data: notice }]);
    expect(listener).toHaveBeenCalledExactlyOnceWith(notice);
  });

  it('a non-breaker error is not mistaken for a trip', () => {
    expect(circuitNoticeFrom(new ApiError(500, { error: 'boom' }, 'boom'))).toBeNull();
    expect(circuitNoticeFrom(new ApiError(429, { error: 'slow down' }, 'slow down'))).toBeNull();
  });
});

describe('error bodies', () => {
  it("an SSE route's pre-stream 400 surfaces the server message, not a generic one", async () => {
    const sse = 'data: {"type": "error", "data": "Deck needs at least 30 known words."}\n\n';
    const err = await throwHttpError(new Response(sse, { status: 400 })).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).message).toBe('Deck needs at least 30 known words.');
  });
});

describe('usage totals refetch', () => {
  let usageEvents = 0;
  const countUsageEvent = () => {
    usageEvents += 1;
  };

  beforeEach(() => {
    usageEvents = 0;
    window.addEventListener(USAGE_CHANGED_EVENT, countUsageEvent);
  });
  afterEach(() => {
    window.removeEventListener(USAGE_CHANGED_EVENT, countUsageEvent);
  });

  it('a stream that errors still fires the usage-changed event once', async () => {
    mockFetch(Response.json({ error: 'model overloaded' }, { status: 502 }));

    const err = await chatApi
      .stream('word')
      .next()
      .catch((e: unknown) => e);

    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).status).toBe(502);
    expect(usageEvents).toBe(1);
  });

  it('a free request does not fire the usage-changed event', async () => {
    mockFetch(Response.json({ mode: 'single-word', systemPrompt: '', userMessage: '' }));

    await promptApi.preview({ newMessage: 'word' });

    expect(usageEvents).toBe(0);
  });
});
