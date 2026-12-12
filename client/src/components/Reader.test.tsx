// @vitest-environment jsdom
import { StrictMode } from 'react';
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, cleanup, waitFor, screen, fireEvent } from '@testing-library/react';
import type { PageTranslation } from 'shared';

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
const putTranslation = vi.fn();
vi.mock('@/lib/api/texts', () => ({
  TEXTS_QUERY_KEY: ['reader', 'texts'],
  textQueryKey: (id: string) => ['reader', 'text', id],
  textsApi: {
    get: async () => {
      const { makePage, makeText } = await import('./reader/testText');
      return makeText({
        pages: [
          makePage({ id: 'p1', content: 'One two. Three four.' }),
          makePage({ id: 'p2', content: 'Five six.' }),
        ],
      });
    },
    update: () => Promise.resolve({ id: 't1' }),
    putPageTranslation: (...a: unknown[]) => putTranslation(...a),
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
vi.mock('@/hooks/useAnki', () => ({
  useLanguages: () => ({ data: [] }),
  usePlatform: () => 'web',
}));
vi.mock('@/hooks/useCircuitStatus', () => ({ useRefreshCircuit: () => () => {} }));
vi.mock('./CardPreview', () => ({ CardPreview: () => null }));

import { Reader } from './Reader';
import { useReaderStore } from './reader/readerStore';
import { useRouter } from '@/lib/router';

// Open the reading view (its route, lib/router.ts).
useRouter.setState({ path: '/reader/read' });
import { QueryWrapper } from './reader/testUtils';

afterEach(() => {
  cleanup();
  passageApi.mockReset();
  putTranslation.mockReset();
  localStorage.clear();
  useReaderStore.setState({ translateArmedFor: null });
});

describe('Reader translation', () => {
  it('opening a page with a mode on spends nothing; only the Translate tap does, once', async () => {
    passageApi.mockRejectedValue(new Error('boom'));
    const ui = (
      <StrictMode>
        <Reader />
      </StrictMode>
    );
    const { rerender } = render(ui, { wrapper: QueryWrapper });
    const button = await screen.findByRole('button', { name: /translate page \(1 ai call\)/i });
    rerender(ui);
    await new Promise((r) => setTimeout(r, 30));
    expect(passageApi).not.toHaveBeenCalled();

    fireEvent.click(button);
    fireEvent.click(button);
    await screen.findByText('boom');
    await new Promise((r) => setTimeout(r, 20));
    expect(passageApi).toHaveBeenCalledTimes(1); // no automatic retry after the failure

    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    await waitFor(() => expect(passageApi).toHaveBeenCalledTimes(2));
  });

  it('once asked, each page turned to is translated once; a page already translated is free', async () => {
    passageApi.mockImplementation((body: { sentences: string[] }) =>
      Promise.resolve({ translations: body.sentences.map((x) => `EN ${x}`) })
    );
    putTranslation.mockImplementation(
      (_t: string, id: string, { sentences, translations }: PageTranslation) =>
        Promise.resolve({ ...pageOf(id), translation: { sentences, translations } })
    );
    render(<Reader />, { wrapper: QueryWrapper });
    fireEvent.click(await screen.findByRole('button', { name: /translate page/i }));
    await screen.findByText('EN One two.');
    expect(putTranslation).toHaveBeenCalledTimes(1); // kept on the server

    fireEvent.click(screen.getAllByRole('button', { name: 'Next' })[0]!);
    await screen.findByText('EN Five six.');
    fireEvent.click(screen.getAllByRole('button', { name: 'Previous' })[0]!);
    await screen.findByText('EN One two.');
    await new Promise((r) => setTimeout(r, 20));
    expect(passageApi).toHaveBeenCalledTimes(2); // page 1, then page 2; going back is free
  });
});

const pageOf = (id: string) => ({
  id,
  content: id === 'p1' ? 'One two. Three four.' : 'Five six.',
  origin: 'paste',
  revision: 1,
  hasImage: false,
});
