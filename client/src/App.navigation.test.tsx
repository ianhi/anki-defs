// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, cleanup, screen, fireEvent } from '@testing-library/react';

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
vi.mock('./components/pdf/PdfPage', () => ({
  PdfPage: ({ onBack }: { onBack: () => void }) => (
    <div>
      pdf screen
      <button onClick={onBack}>Back</button>
    </div>
  ),
}));

// A photo screen holding results, as PhotoCapture does mid-job.
vi.mock('./components/photo/PhotoCapture', async () => {
  const { useLeaveWarning } = await import('./lib/leaveGuard');
  return {
    PhotoCapture: ({ mode, onBack }: { mode: string; onBack: () => void }) => {
      useLeaveWarning('Discard the results?');
      return (
        <div>
          photo screen {mode}
          <button onClick={onBack}>Back</button>
        </div>
      );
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
vi.mock('./hooks/useTokenUsage', () => ({
  useTokenUsage: () => ({ today: {}, lifetime: { requestCount: 0 }, reset: () => {} }),
}));
vi.mock('./hooks/useAnki', () => ({
  useAnkiSync: () => ({ mutate: () => {}, isPending: false }),
  useAnkiStatus: () => ({ data: false }),
}));

import App from './App';

const click = (name: string | RegExp) => fireEvent.click(screen.getByRole('button', { name }));
const showing = (text: string) => expect(screen.queryByText(text)).not.toBeNull();

beforeEach(() => localStorage.clear());
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('Bulk navigation', () => {
  it('tile -> source -> Back -> Bulk home -> Back -> Chat; header switches modes', () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    render(<App />);
    showing('chat screen');

    click('Bulk');
    click(/word list photo/i);
    showing('photo screen vocab');
    click('Back');
    click(/exercise photo/i);
    showing('photo screen cloze');
    click('Back');
    click(/^PDF/);
    showing('pdf screen');
    click('Back');
    // Bulk home: Back goes to Chat.
    click('Back');
    showing('chat screen');

    click('Reader');
    showing('reader screen');
    click('Bulk');
    expect(screen.getByRole('button', { name: /word list photo/i })).toBeTruthy();
    // Tapping the active non-Chat segment returns to Chat.
    click('Bulk');
    showing('chat screen');
  });

  it('asks before dropping Bulk results; Cancel keeps you there', () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    render(<App />);
    click('Bulk');
    click(/word list photo/i);

    click('Reader');
    click('Back');
    expect(confirm).toHaveBeenCalledTimes(2);
    showing('photo screen vocab');

    confirm.mockReturnValue(true);
    click('Chat');
    showing('chat screen');
  });
});
