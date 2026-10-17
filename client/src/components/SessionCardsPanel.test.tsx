// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, cleanup, screen, fireEvent, waitFor } from '@testing-library/react';
import type { PendingCard } from 'shared';

const createMutate = vi.fn();
const promote = vi.fn();

vi.mock('@/lib/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/lib/api')>()),
  sessionApi: { promotePending: (...a: unknown[]) => promote(...a) },
}));

const cards: PendingCard[] = Array.from({ length: 6 }, (_, i) => ({
  id: `c${i}`,
  word: `w${i}`,
  definition: 'd',
  nativeDefinition: '',
  exampleSentence: '',
  sentenceTranslation: '',
  deckName: 'D',
})) as PendingCard[];

vi.mock('@/hooks/useSessionCards', () => {
  const state = { fetchState: async () => {} };
  const useSessionCards = Object.assign(
    () => ({
      cards: [],
      pendingQueue: cards,
      ops: [],
      removeCard: () => {},
      removeFromPendingQueue: () => {},
      clearCards: () => {},
      retrySave: () => {},
    }),
    { getState: () => state }
  );
  return { useSessionCards };
});
vi.mock('@/hooks/useAnki', () => ({
  useCreateNote: () => ({ mutateAsync: (...a: unknown[]) => createMutate(...a) }),
  useAnkiStatus: () => ({ data: true }),
}));

const settings = {
  defaultDeck: 'D',
  vocabCardTemplates: [],
  ttsEnabled: true,
  _ttsEffective: { en: { provider: 'google' } },
};
vi.mock('@/hooks/useSettings', () => {
  const store = (sel: (s: unknown) => unknown) => sel({ settings });
  store.getState = () => ({ settings, resolveActiveLanguage: () => 'en' });
  return { useSettingsStore: store };
});

import { ApiError } from '@/lib/api';
import { SessionCardsPanel } from './SessionCardsPanel';

afterEach(() => {
  cleanup();
  createMutate.mockReset();
  promote.mockReset();
  vi.restoreAllMocks();
});

describe('Sync All with embedded audio', () => {
  it('asks before more than 5 notes and makes no calls when declined', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    render(<SessionCardsPanel />);
    fireEvent.click(screen.getByRole('button', { name: /Sync All/ }));
    await new Promise((r) => setTimeout(r, 20));
    expect(confirm).toHaveBeenCalledTimes(1);
    expect(confirm.mock.calls[0]![0]).toContain('12 audio clips');
    expect(createMutate).not.toHaveBeenCalled();
  });

  it('stops after the first breaker 429 instead of continuing through the rest', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    const notice = { title: 'Paused', advice: [] };
    createMutate.mockRejectedValue(new ApiError(429, { error: 'tripped', notice }, 'tripped'));
    render(<SessionCardsPanel />);
    fireEvent.click(screen.getByRole('button', { name: /Sync All/ }));
    await waitFor(() => expect(createMutate).toHaveBeenCalledTimes(1));
    await new Promise((r) => setTimeout(r, 30));
    expect(createMutate).toHaveBeenCalledTimes(1);
  });
});
