// @vitest-environment jsdom
import type { ReactNode } from 'react';
import { describe, it, expect, vi, afterEach } from 'vitest';
import { renderHook, cleanup } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { DEFAULT_SETTINGS } from 'shared';
import type { LanguageEntry, TextWithPages } from 'shared';

vi.mock('@/lib/api/settings', () => ({
  settingsApi: { get: () => new Promise(() => {}), update: vi.fn() },
}));

import { useCardDestination } from './useCardDestination';
import { useSettingsStore } from './useSettings';
import { useRouter } from '@/lib/router';
import { useReaderStore } from '@/components/reader/readerStore';
import { textQueryKey } from '@/lib/api/texts';

const entry = (code: string, decks: Partial<LanguageEntry>): LanguageEntry => ({
  code,
  tts: { provider: null, voices: [] },
  ...decks,
});

const bangla = {
  id: 't1',
  language: 'bn-IN',
  title: 'শিবু আর রাক্ষসের কথা!',
} as TextWithPages;

function destination(path: string, textId: string | null) {
  const client = new QueryClient();
  client.setQueryData(textQueryKey('t1'), bangla);
  useRouter.setState({ path });
  useReaderStore.setState({ textId });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  return renderHook(() => useCardDestination(), { wrapper }).result.current;
}

function configure(languages: LanguageEntry[], activeLanguage: string) {
  useSettingsStore.setState({ settings: { ...DEFAULT_SETTINGS, languages, activeLanguage } });
}

afterEach(cleanup);

describe('where a card goes', () => {
  it('Chat cards go to the Chat deck of the active language, untagged', () => {
    configure(
      [entry('es-MX', { chatDeck: 'Spanish' }), entry('bn-IN', { chatDeck: 'Bangla' })],
      'es-MX'
    );
    expect(destination('/', null)).toEqual({ language: 'es-MX', deck: 'Spanish', tags: [] });
  });

  it("a Reader card goes to the open Text's language's Reader deck, tagged with its title", () => {
    configure(
      [
        entry('es-MX', { chatDeck: 'Spanish' }),
        entry('bn-IN', { chatDeck: 'Bangla', readerDeck: 'Immersion' }),
      ],
      'es-MX' // the header says Spanish; the Text is Bangla
    );
    expect(destination('/reader/read', 't1')).toEqual({
      language: 'bn-IN',
      deck: 'Immersion',
      tags: ['reader', 'text::শিবু-আর-রাক্ষসের-কথা'],
    });
  });

  it('an unset Reader deck is the Chat deck', () => {
    configure([entry('bn-IN', { chatDeck: 'Bangla' })], 'bn-IN');
    expect(destination('/reader/read', 't1').deck).toBe('Bangla');
  });
});
