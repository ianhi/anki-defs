// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, cleanup, waitFor, screen, fireEvent } from '@testing-library/react';

// The persisted store hydrates when Reader is imported, so seed storage first.
const seed = vi.hoisted(() => (failed: boolean, autoCheckPages: boolean) => {
  const state = {
    textId: 't1',
    page: 0,
    draft: '',
    editing: false,
    translationMode: 'off',
    translationCache: null,
    showComprehensibility: true,
    autoCheckPages,
    comprehensibilityCache: null,
    failedAttempts: failed ? ['comprehensibility\u0000D\u0000One two. Three four.'] : [],
  };
  localStorage.setItem('anki-defs-reader', JSON.stringify({ state, version: 3 }));
});

const comprehensibilityApi = vi.fn();
vi.mock('@/lib/api/chat', () => ({ translateApi: {}, chatApi: {} }));
vi.mock('@/lib/api/texts', () => ({
  TEXTS_QUERY_KEY: ['reader', 'texts'],
  textQueryKey: (id: string) => ['reader', 'text', id],
  textsApi: {
    get: async () => (await import('./reader/testText')).makeText(),
  },
}));
vi.mock('@/lib/api/anki', () => ({
  ankiApi: { comprehensibility: (...a: unknown[]) => comprehensibilityApi(...a) },
}));
vi.mock('@/hooks/useSettings', () => ({
  useSettingsStore: (sel: (s: unknown) => unknown) =>
    sel({
      settings: {
        languages: [{ code: 'en', chatDeck: 'D' }],
        activeLanguage: 'en',
        leftHanded: false,
      },
    }),
}));
vi.mock('@/hooks/useSessionCards', () => ({
  useSessionCards: () => ({ cards: [], pendingQueue: [], getWordsByLemma: () => new Map() }),
}));
vi.mock('@/hooks/useAnki', () => ({
  useLanguages: () => ({ data: [] }),
  usePlatform: () => 'web',
}));
vi.mock('@/hooks/useCircuitStatus', () => ({ useRefreshCircuit: () => () => {} }));
vi.mock('./CardPreview', () => ({ CardPreview: () => null }));

afterEach(() => {
  cleanup();
  comprehensibilityApi.mockReset();
  localStorage.clear();
  vi.resetModules();
});

async function mountReader(failed: boolean, autoCheckPages = true) {
  seed(failed, autoCheckPages);
  comprehensibilityApi.mockImplementation(async function* () {
    await new Promise(() => {}); // never settles
    yield* [];
  });
  const { Reader } = await import('./Reader');
  // Open the reading view (its route, lib/router.ts).
  (await import('@/lib/router')).useRouter.setState({ path: '/reader/read' });
  const { QueryWrapper } = await import('./reader/testUtils');
  render(<Reader />, { wrapper: QueryWrapper });
}

describe('Highlight unknown on a page', () => {
  it('waits for a tap unless pages are checked by themselves, then runs once', async () => {
    await mountReader(false, false);
    const button = await screen.findByRole('button', { name: /highlight unknown on this page/i });
    await new Promise((r) => setTimeout(r, 30));
    expect(comprehensibilityApi).not.toHaveBeenCalled();

    fireEvent.click(button);
    await waitFor(() => expect(comprehensibilityApi).toHaveBeenCalledTimes(1));
    await new Promise((r) => setTimeout(r, 30));
    expect(comprehensibilityApi).toHaveBeenCalledTimes(1);
  });
});

describe('Reader comprehensibility index-build confirmation', () => {
  it('the automatic run never passes confirmIndexBuild', async () => {
    await mountReader(false);
    await waitFor(() => expect(comprehensibilityApi).toHaveBeenCalledTimes(1));
    expect(comprehensibilityApi.mock.calls[0]![0]).not.toHaveProperty('confirmIndexBuild');
    expect(comprehensibilityApi.mock.calls[0]![0]).not.toHaveProperty('retryIndexBuild');
  });

  it('the Retry click lifts the backoff (retryIndexBuild) without confirming a build, once', async () => {
    await mountReader(true);
    await screen.findByText(/did not finish last time/);
    await new Promise((r) => setTimeout(r, 30));
    expect(comprehensibilityApi).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    await waitFor(() => expect(comprehensibilityApi).toHaveBeenCalledTimes(1));
    expect(comprehensibilityApi.mock.calls[0]![0]).toMatchObject({ retryIndexBuild: true });
    expect(comprehensibilityApi.mock.calls[0]![0]).not.toHaveProperty('confirmIndexBuild');
    await new Promise((r) => setTimeout(r, 30));
    expect(comprehensibilityApi).toHaveBeenCalledTimes(1);
  });
});
