// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { renderHook, act, cleanup } from '@testing-library/react';

// Each chatApi.stream call yields once its gate resolves; abort ends it with AbortError.
const gates: Array<{ release: () => void; signal: AbortSignal }> = [];
vi.mock('@/lib/api/chat', () => ({
  chatApi: {
    stream: (...args: unknown[]) => {
      const signal = args[args.length - 1] as AbortSignal;
      return (async function* () {
        await new Promise<void>((resolve, reject) => {
          gates.push({ release: resolve, signal });
          signal.addEventListener('abort', () => {
            const e = new Error('aborted');
            e.name = 'AbortError';
            reject(e);
          });
        });
        yield { type: 'done' } as const;
      })();
    },
  },
}));
vi.mock('@/hooks/useSettings', () => ({
  useSettingsStore: { getState: () => ({ settings: { defaultDeck: 'D' } }) },
}));
vi.mock('./useTokenUsage', () => ({ useTokenUsage: { getState: () => ({ addUsage: vi.fn() }) } }));

const { useChat, useChatStore } = await import('./useChat');

const assistantIds = () =>
  useChatStore
    .getState()
    .messages.filter((m) => m.role === 'assistant')
    .map((m) => m.id);

describe('per-message streaming state', () => {
  beforeEach(() => {
    gates.length = 0;
    useChatStore.setState({ messages: [], streamingIds: [] });
  });
  afterEach(cleanup);

  it('tracks two concurrent messages; finishing the first leaves the second loading', async () => {
    const { result } = renderHook(() => useChat());
    await act(async () => {
      void result.current.sendMessage('one');
      void result.current.sendMessage('two');
    });
    const [a, b] = assistantIds() as [string, string];
    expect(result.current.streamingIds).toEqual([a, b]);

    await act(async () => {
      gates[0]!.release();
    });
    expect(result.current.streamingIds).toEqual([b]);
  });

  it('aborts one stream independently without clearing the other indicator', async () => {
    const { result } = renderHook(() => useChat());
    await act(async () => {
      void result.current.sendMessage('one');
      void result.current.sendMessage('two');
    });
    const [a, b] = assistantIds() as [string, string];

    await act(async () => {
      result.current.stopMessage(a);
    });
    expect(gates[0]!.signal.aborted).toBe(true);
    expect(gates[1]!.signal.aborted).toBe(false);
    expect(result.current.streamingIds).toEqual([b]);
  });
});
