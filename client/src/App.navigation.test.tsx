// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, cleanup, screen, fireEvent, act } from '@testing-library/react';

// Heavy neighbours are stubbed; the navigation, the real router and the real leave guard run.
const stub = vi.hoisted(() => (name: string) => {
  const Stub = () => <div>{name}</div>;
  return Stub;
});
vi.mock('./components/Chat', () => ({ Chat: stub('chat screen') }));
vi.mock('./components/Settings', () => ({ Settings: stub('settings') }));
vi.mock('./components/OnboardingModal', () => ({ OnboardingModal: stub('onboarding') }));
vi.mock('./components/HelpPage', () => ({ HelpPage: stub('help') }));
vi.mock('./components/HeaderLanguageSelector', () => ({
  HeaderLanguageSelector: stub('languages'),
}));
vi.mock('./components/HistoryPanel', () => ({ HistoryPanel: stub('history') }));
vi.mock('./components/NoteTypeHealth', () => ({ NoteTypeHealth: () => null }));
vi.mock('./components/TokenDisplay', () => ({ TokenDisplay: () => null }));
vi.mock('./components/CircuitBreakerBanner', () => ({ CircuitBreakerBanner: () => null }));
vi.mock('./components/UnauthorizedBanner', () => ({ UnauthorizedBanner: () => null }));
// The Reader stub shows the path; a card screen holds results, as PhotoCapture does mid-job.
vi.mock('./components/Reader', async () => {
  const { useLeaveWarning } = await import('./lib/leaveGuard');
  const { useRouter } = await import('./lib/router');
  return {
    Reader: () => {
      const path = useRouter((s) => s.path);
      const cards = path === '/reader/photo/words';
      useLeaveWarning(cards ? 'Discard the results?' : null);
      return <div>{cards ? 'photo cards screen' : `reader screen ${path}`}</div>;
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
  useAuthDenied: () => false,
  usePlatform: () => 'web',
}));
vi.mock('./hooks/useCircuitStatus', () => ({ useCircuitStatus: () => ({ data: undefined }) }));

import App from './App';
import { useRouter } from './lib/router';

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
    expect(screen.queryByRole('button', { name: 'Bulk' })).toBeNull();

    await click('Reader');
    useRouter.getState().navigate('/reader/photo/words');
    await act(() => new Promise((r) => setTimeout(r, 20)));
    showing('photo cards screen');
    await click('Back');
    expect(window.location.pathname).toBe('/reader/photo');
    await browserBack();
    expect(window.location.pathname).toBe('/reader');
    await click('Back');
    showing('chat screen');

    // Tapping the active non-Chat segment returns to Chat.
    await click('Reader');
    await click('Reader');
    showing('chat screen');
  });

  it('asks before dropping card results, also on the browser Back; Cancel keeps you there', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    render(<App />);
    await click('Reader');
    useRouter.getState().navigate('/reader/photo/words');
    await act(() => new Promise((r) => setTimeout(r, 20)));

    await click('Reader');
    await click('Back');
    await browserBack();
    expect(confirm).toHaveBeenCalledTimes(3);
    showing('photo cards screen');
    expect(window.location.pathname).toBe('/reader/photo/words');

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
    showing('reader screen /reader');
  });
});
