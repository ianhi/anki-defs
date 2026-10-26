// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, cleanup, screen, fireEvent, act } from '@testing-library/react';

// Heavy neighbours are stubbed; the navigation, the real BulkHome and the real leave guard run.
const stub = vi.hoisted(() => (name: string) => {
  const Stub = () => <div>{name}</div>;
  return Stub;
});
vi.mock('./components/Chat', () => ({ Chat: stub('chat screen') }));
vi.mock('./components/Settings', () => ({ Settings: stub('settings') }));
vi.mock('./components/OnboardingModal', () => ({ OnboardingModal: stub('onboarding') }));
vi.mock('./components/HelpPage', () => ({ HelpPage: stub('help') }));
vi.mock('./components/HeaderDeckSelector', () => ({ HeaderDeckSelector: stub('decks') }));
vi.mock('./components/HistoryPanel', () => ({ HistoryPanel: stub('history') }));
vi.mock('./components/NoteTypeHealth', () => ({ NoteTypeHealth: () => null }));
vi.mock('./components/TokenDisplay', () => ({ TokenDisplay: () => null }));
vi.mock('./components/CircuitBreakerBanner', () => ({ CircuitBreakerBanner: () => null }));
vi.mock('./components/UnauthorizedBanner', () => ({ UnauthorizedBanner: () => null }));
vi.mock('./components/Reader', () => ({ Reader: stub('reader screen') }));
vi.mock('./components/pdf/PdfPage', () => ({ PdfPage: stub('pdf screen') }));

// A photo screen holding results, as PhotoCapture does mid-job.
vi.mock('./components/photo/PhotoCapture', async () => {
  const { useLeaveWarning } = await import('./lib/leaveGuard');
  return {
    PhotoCapture: ({ mode }: { mode: string }) => {
      useLeaveWarning('Discard the results?');
      return <div>photo screen {mode}</div>;
    },
  };
});

vi.mock('./hooks/useSessionCards', () => ({
  useSessionCards: () => ({ pendingQueue: [] }),
  initSessionCards: () => () => {},
}));
vi.mock('./hooks/useSettings', () => ({
  useSettingsStore: (sel: (s: unknown) => unknown) =>
    sel({ settings: { onboardingComplete: true, openRouterApiKey: 'k' }, isLoaded: true }),
}));
vi.mock('./hooks/useModelPrices', () => ({ useModelPrices: () => {} }));
vi.mock('./hooks/useTokenUsage', () => ({
  useTokenUsage: () => ({ today: {}, lifetime: { requestCount: 0 }, reset: () => {} }),
}));
vi.mock('./hooks/useAnki', () => ({
  useAnkiSync: () => ({ mutate: () => {}, isPending: false }),
  useAnkiStatus: () => ({ data: false }),
}));

import App from './App';

// Going up or sideways steps the browser history back first; its popstate is asynchronous.
const click = async (name: string | RegExp) => {
  fireEvent.click(screen.getByRole('button', { name }));
  await act(() => new Promise((r) => setTimeout(r, 20)));
};
const showing = (text: string) => expect(screen.queryByText(text)).not.toBeNull();
const browserBack = async () => {
  window.history.back();
  await act(() => new Promise((r) => setTimeout(r, 20)));
};

beforeEach(() => {
  localStorage.clear();
  window.history.replaceState(null, '', '/');
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('Navigation (URL routes, lib/router.ts)', () => {
  it('Back goes up one level, never sideways; the browser Back does the same', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    render(<App />);
    showing('chat screen');

    await click('Bulk');
    await click(/word list photo/i);
    showing('photo screen vocab');
    expect(window.location.pathname).toBe('/bulk/words');
    await click('Back');
    await click(/^PDF/);
    showing('pdf screen');
    await browserBack();
    expect(window.location.pathname).toBe('/bulk');
    await click('Back');
    showing('chat screen');

    // Sideways through the header, then Back: up to Chat, not back to Bulk.
    await click('Bulk');
    await click(/exercise photo/i);
    await click('Reader');
    showing('reader screen');
    await browserBack();
    showing('chat screen');
    // Tapping the active non-Chat segment returns to Chat.
    await click('Bulk');
    await click('Bulk');
    showing('chat screen');
  });

  it('asks before dropping Bulk results, also on the browser Back; Cancel keeps you there', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    render(<App />);
    await click('Bulk');
    await click(/word list photo/i);

    await click('Reader');
    await click('Back');
    await browserBack();
    expect(confirm).toHaveBeenCalledTimes(3);
    showing('photo screen vocab');
    expect(window.location.pathname).toBe('/bulk/words');

    confirm.mockReturnValue(true);
    await click('Chat');
    showing('chat screen');
  });

  it('the browser Back closes Settings first', async () => {
    render(<App />);
    await click('Reader');
    fireEvent.click(screen.getByRole('button', { name: 'Settings' }));
    showing('settings');
    await browserBack();
    expect(screen.queryByText('settings')).toBeNull();
    showing('reader screen');
  });
});
