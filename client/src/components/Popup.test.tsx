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
  it('looks a single word up once on open, and not again on a remount or reload', async () => {
    const view = openPopup('ভাত', true);
    await act(async () => {});
    expect(calls.map((c) => [c.text, c.deck, c.words])).toEqual([['ভাত', 'Bangla', undefined]]);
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

  it('makes no call for a word without run=1 until Look up is tapped, then exactly one', async () => {
    openPopup('ভাত', false);
    await act(async () => {});
    expect(calls).toHaveLength(0);
    fireEvent.click(screen.getByRole('button', { name: /look up/i }));
    await act(async () => {});
    expect(calls).toHaveLength(1);
  });

  it('a sentence makes no call on open; chosen words go out together in one call', async () => {
    openPopup(SENTENCE, true);
    await act(async () => {});
    expect(calls).toHaveLength(0);

    fireEvent.click(screen.getByRole('button', { name: 'আমি' }));
    fireEvent.click(screen.getByRole('button', { name: 'ভাত' }));
    fireEvent.click(screen.getByRole('button', { name: 'খাই' }));
    fireEvent.click(screen.getByRole('button', { name: 'খাই' })); // unchosen
    await act(async () => {});
    expect(calls).toHaveLength(0);

    fireEvent.click(screen.getByRole('button', { name: /look up 2 words/i }));
    await act(async () => {});
    expect(calls).toHaveLength(1);
    expect(calls[0]).toMatchObject({ text: SENTENCE, deck: 'Bangla', words: ['আমি', 'ভাত'] });

    // A word already looked up can't be chosen again, so nothing is left to send.
    fireEvent.click(screen.getByRole('button', { name: 'ভাত' }));
    expect(screen.getByRole('button', { name: /look up word/i })).toHaveProperty('disabled', true);
  });

  it('looks the whole sentence up once', async () => {
    openPopup(SENTENCE, true);
    await act(async () => {});
    fireEvent.click(screen.getByRole('button', { name: /whole sentence/i }));
    await act(async () => {});
    expect(calls.map((c) => [c.text, c.words])).toEqual([[SENTENCE, undefined]]);
    expect(screen.queryByRole('button', { name: /whole sentence/i })).toBeNull();
  });

  it('Close aborts a lookup still streaming', async () => {
    const assign = vi.fn();
    vi.spyOn(window, 'location', 'get').mockReturnValue({
      ...window.location,
      pathname: '/popup',
      hash: `#id=close&text=${encodeURIComponent('ভাত')}&run=1`,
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
    openPopup('ভাত', true);
    await act(async () => {
      gates[0]?.();
    });
    expect(screen.queryByText('from Chat')).toBeNull();
    expect(useChatStore.getState().messages.length).toBeGreaterThan(0);
    expect(localStorage.getItem('anki-defs-chat')).toBe(CHAT_SAVED);
  });
});

describe('markChosen', () => {
  it('marks each chosen word in the sentences that hold one', async () => {
    const { markChosen } = await import('./Popup');
    const { tokenizePassage } = await import('@/lib/tokenize');
    const text = 'আমি ভাত খাই। তুমি জল খাও।';
    const t = tokenizePassage(text, 'bn-IN');
    const start = (w: string) => t.tokens.find((x) => x.text === w)!.start;
    expect(markChosen(t, [start('খাও'), start('আমি'), start('জল')])).toBe(
      '**আমি** ভাত খাই। তুমি **জল** **খাও**।'
    );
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
