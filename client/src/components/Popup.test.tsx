// @vitest-environment jsdom
import { StrictMode } from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, cleanup, screen, fireEvent, act } from '@testing-library/react';

// The page is the popup, and Chat (in the main window) holds a message in the shared storage.
const CHAT_SAVED = JSON.stringify({
  state: { messages: [{ id: 'm1', role: 'user', content: 'from Chat', timestamp: 1 }] },
  version: 0,
});
const settingsState = vi.hoisted(() => {
  window.history.replaceState(null, '', '/popup');
  localStorage.setItem(
    'anki-defs-chat',
    JSON.stringify({
      state: { messages: [{ id: 'm1', role: 'user', content: 'from Chat', timestamp: 1 }] },
      version: 0,
    })
  );
  return {
    settings: {
      languages: [{ code: 'bn-IN', chatDeck: 'Bangla' }],
      activeLanguage: 'bn-IN',
      leftHanded: false,
      vocabCardTemplates: [],
    },
    isLoaded: true,
  };
});

// Each stream waits for its gate; an abort ends it with AbortError.
const calls: Array<{ text: string; deck: string; words?: string[]; signal: AbortSignal }> = [];
const gates: Array<() => void> = [];
vi.mock('@/lib/api/chat', () => ({
  chatApi: {
    stream: (text: string, deck: string, words: string[] | undefined, ...rest: unknown[]) => {
      const signal = rest[rest.length - 1] as AbortSignal;
      calls.push({ text, deck, words, signal });
      return (async function* () {
        await new Promise<void>((resolve, reject) => {
          gates.push(resolve);
          signal.addEventListener('abort', () => {
            const e = new Error('aborted');
            e.name = 'AbortError';
            reject(e);
          });
        });
        yield { type: 'text', data: 'An answer' } as const;
        yield { type: 'done' } as const;
      })();
    },
  },
}));
vi.mock('@/hooks/useSettings', () => {
  const store = (sel: (s: unknown) => unknown) => sel(settingsState);
  store.getState = () => settingsState;
  return { useSettingsStore: store };
});
vi.mock('@/hooks/useAnki', () => ({
  useLanguages: () => ({ data: [{ code: 'bn-IN', script: 'bengali' }] }),
  usePlatform: () => 'android',
  useAnkiStatus: () => ({ data: true }),
  useCreateNote: () => ({ mutateAsync: vi.fn() }),
}));
vi.mock('@/hooks/useSessionCards', () => ({
  initSessionCards: () => () => {},
  useSessionCards: () => ({
    cards: [],
    pendingQueue: [],
    getWordsByLemma: () => new Set(),
    hasWord: () => false,
  }),
}));
vi.mock('./CircuitBreakerBanner', () => ({ CircuitBreakerBanner: () => null }));
vi.mock('./UnauthorizedBanner', () => ({ UnauthorizedBanner: () => null }));
vi.mock('./AnkiDroidBanner', () => ({ AnkiDroidBanner: () => null }));
vi.mock('./CardPreview', () => ({ CardPreview: () => null }));
vi.mock('@/hooks/useTokenUsage', () => ({
  useTokenUsage: { getState: () => ({ addUsage: vi.fn() }) },
}));

const { Popup } = await import('./Popup');
const { useChatStore } = await import('@/hooks/useChat');
const { QueryWrapper } = await import('./reader/testUtils');

const SENTENCE = 'আমি ভাত খাই।';
let intent = 0;

/** Opens the popup as the host does for a new intent (`run` only on its first load). */
function openPopup(text: string, run: boolean) {
  intent++;
  const params = new URLSearchParams({ id: `intent-${intent}`, text });
  if (run) params.set('run', '1');
  window.history.replaceState(null, '', `/popup#${params.toString()}`);
  return render(
    <StrictMode>
      <QueryWrapper>
        <Popup />
      </QueryWrapper>
    </StrictMode>
  );
}

beforeEach(() => {
  calls.length = 0;
  gates.length = 0;
  useChatStore.setState({ messages: [], streamingIds: [] });
});
afterEach(cleanup);

describe('popup lookups', () => {
  it('looks a selected sentence up once on open, and not again on a remount or reload', async () => {
    const view = openPopup(SENTENCE, true);
    await act(async () => {});
    expect(calls.map((c) => [c.text, c.deck, c.words])).toEqual([[SENTENCE, 'Bangla', undefined]]);
    expect(window.location.hash).not.toContain('run=1');

    view.unmount();
    render(
      <QueryWrapper>
        <Popup />
      </QueryWrapper>
    );
    await act(async () => {});
    expect(calls).toHaveLength(1);
  });

  it('makes no call without run=1 until Look up is tapped, then exactly one', async () => {
    openPopup(SENTENCE, false);
    await act(async () => {});
    expect(calls).toHaveLength(0);
    fireEvent.click(screen.getByRole('button', { name: /look up/i }));
    await act(async () => {});
    expect(calls).toHaveLength(1);
  });

  it('a word tap in the sentence makes one call with the sentence; tapping it again makes none', async () => {
    openPopup(SENTENCE, true);
    await act(async () => {});
    expect(calls).toHaveLength(1);

    const word = screen.getByRole('button', { name: 'ভাত' });
    fireEvent.click(word);
    await act(async () => {});
    expect(calls).toHaveLength(2);
    expect(calls[1]).toMatchObject({ text: SENTENCE, deck: 'Bangla', words: ['ভাত'] });

    fireEvent.click(screen.getByRole('button', { name: 'ভাত' }));
    await act(async () => {});
    expect(calls).toHaveLength(2);
  });

  it('Close aborts a lookup still streaming', async () => {
    const assign = vi.fn();
    vi.spyOn(window, 'location', 'get').mockReturnValue({
      ...window.location,
      pathname: '/popup',
      hash: `#id=close&text=${encodeURIComponent(SENTENCE)}&run=1`,
      assign,
    } as Location);
    try {
      render(
        <QueryWrapper>
          <Popup />
        </QueryWrapper>
      );
      await act(async () => {});
      expect(calls).toHaveLength(1);
      fireEvent.click(screen.getByRole('button', { name: 'Close' }));
      expect(calls[0]?.signal.aborted).toBe(true);
      expect(assign).toHaveBeenCalledWith('/android/close-popup');
    } finally {
      vi.restoreAllMocks();
    }
  });

  it("never shows or writes Chat's saved messages", async () => {
    openPopup(SENTENCE, true);
    await act(async () => {
      gates[0]?.();
    });
    expect(screen.queryByText('from Chat')).toBeNull();
    expect(useChatStore.getState().messages.length).toBeGreaterThan(0);
    expect(localStorage.getItem('anki-defs-chat')).toBe(CHAT_SAVED);
  });
});

describe('popupLanguage', () => {
  it('picks the studied language written in the selection’s script, even a short word', async () => {
    const { popupLanguage } = await import('./Popup');
    const files = [
      { code: 'bn-IN', script: 'bengali' },
      { code: 'es-MX', script: 'latin' },
    ];
    const langs = [
      { code: 'es-MX', chatDeck: 'Es' },
      { code: 'bn-IN', chatDeck: 'Bn' },
    ] as never;
    expect(popupLanguage('ভাত', langs, 'es-MX', files)).toEqual({ code: 'bn-IN' });
    expect(popupLanguage('casa', langs, 'bn-IN', files)).toEqual({ code: 'es-MX' });
    expect(typeof popupLanguage('தமிழ்', langs, 'bn-IN', files)).toBe('string');
  });
});
