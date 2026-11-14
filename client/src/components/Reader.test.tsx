// @vitest-environment jsdom
import { StrictMode } from 'react';
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, cleanup, waitFor } from '@testing-library/react';

// The persisted store hydrates when Reader is imported, so seed storage first.
vi.hoisted(() => {
  const state = {
    textId: 't1',
    page: 0,
    draft: '',
    editing: false,
    translationMode: 'inline',
    translationCache: null,
    showComprehensibility: false,
    comprehensibilityCache: null,
    failedAttempts: [],
  };
  localStorage.setItem('anki-defs-reader', JSON.stringify({ state, version: 3 }));
});

const passageApi = vi.fn();
vi.mock('@/lib/api/chat', () => ({
  translateApi: { passage: (...a: unknown[]) => passageApi(...a) },
  chatApi: {},
}));
vi.mock('@/lib/api/texts', () => ({
  TEXTS_QUERY_KEY: ['reader', 'texts'],
  textQueryKey: (id: string) => ['reader', 'text', id],
  textsApi: {
    get: async () => ({
      id: 't1',
      language: 'en',
      title: 'One two.',
      source: 'paste',
      pageCount: 1,
      position: 0,
      createdAt: 1,
      updatedAt: 1,
      pages: [{ index: 0, content: 'One two. Three four.' }],
    }),
  },
}));
vi.mock('@/lib/api/anki', () => ({ ankiApi: {} }));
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
vi.mock('@/hooks/useAnki', () => ({ useLanguages: () => ({ data: [] }) }));
vi.mock('@/hooks/useCircuitStatus', () => ({ useRefreshCircuit: () => () => {} }));
vi.mock('./CardPreview', () => ({ CardPreview: () => null }));

import { Reader } from './Reader';
import { useRouter } from '@/lib/router';

// Open the reading view (its route, lib/router.ts).
useRouter.setState({ path: '/reader/read' });
import { QueryWrapper } from './reader/testUtils';

afterEach(() => {
  cleanup();
  passageApi.mockReset();
  localStorage.clear();
});

describe('Reader translation effect', () => {
  it('sends one request under StrictMode and does not retry after a failure', async () => {
    passageApi.mockRejectedValue(new Error('boom'));
    const ui = (
      <StrictMode>
        <Reader />
      </StrictMode>
    );
    const { rerender } = render(ui, { wrapper: QueryWrapper });
    await waitFor(() => expect(passageApi).toHaveBeenCalledTimes(1));
    await new Promise((r) => setTimeout(r, 20));
    rerender(ui);
    await new Promise((r) => setTimeout(r, 20));
    expect(passageApi).toHaveBeenCalledTimes(1);
  });
});
