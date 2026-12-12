import { lazy, Suspense, useState, useEffect, useRef } from 'react';
import { Chat } from './components/Chat';
import { Settings, type SettingsTab } from './components/Settings';
import { MissingKeyBanner } from './components/MissingKeyBanner';
import { OnboardingModal } from './components/OnboardingModal';
import { HelpPage } from './components/HelpPage';
import { ModeSwitch, type Mode } from './components/ModeSwitch';
import { useRouter, initRouter } from './lib/router';
import { ScreenBar } from './components/ScreenBar';
import { Reader } from './components/Reader';
import { HeaderLanguageSelector } from './components/HeaderLanguageSelector';
import { HistoryPanel } from './components/HistoryPanel';
import { NoteTypeHealth } from './components/NoteTypeHealth';
import { TokenDisplay } from './components/TokenDisplay';
import { CircuitBreakerBanner } from './components/CircuitBreakerBanner';
import { UnauthorizedBanner } from './components/UnauthorizedBanner';
import { AnkiDroidBanner } from './components/AnkiDroidBanner';
import { ErrorBoundary } from './components/ErrorBoundary';
import { SettingsIcon, X, RefreshCw, History, AlertTriangle, HelpCircle } from 'lucide-react';
import { Button } from './components/ui/Button';
import { useSessionCards, initSessionCards } from './hooks/useSessionCards';
import { useSettingsStore } from './hooks/useSettings';
import { useTokenUsage } from './hooks/useTokenUsage';
import { useAutoHideHeader } from './hooks/useAutoHideHeader';
import { cn } from './lib/utils';
import { useModelPrices } from './hooks/useModelPrices';
import { useAnkiSync, useAnkiStatus, useAuthDenied } from './hooks/useAnki';
import { useCircuitStatus } from './hooks/useCircuitStatus';
import { isPopupPage } from './lib/popupPage';
import { Popup } from './components/Popup';
// Dev-only demo page. `PromptPreview` can fire dozens of parallel paid streams, so
// it is neither reachable nor bundled in production: Vite folds the DEV branch away.
const demoParam = import.meta.env.DEV
  ? new URLSearchParams(window.location.search).get('demo')
  : null;
const PromptPreview = import.meta.env.DEV
  ? lazy(() => import('./components/PromptPreview').then((m) => ({ default: m.PromptPreview })))
  : null;

export default function App() {
  if (PromptPreview && demoParam === 'prompts') {
    return (
      <Suspense fallback={null}>
        <PromptPreview />
      </Suspense>
    );
  }

  // Android's select-text popup: its own page, without the app's chrome or router.
  if (isPopupPage()) return <Popup />;

  return <MainApp />;
}

function needsOnboarding(settings: {
  openRouterApiKey: string;
  onboardingComplete?: boolean;
}): boolean {
  if (settings.onboardingComplete) return false;
  return !settings.openRouterApiKey;
}

/** The mode a screen belongs to. */
function modeOf(path: string): Mode {
  return path.startsWith('/reader') ? 'reader' : 'chat';
}

function MainApp() {
  useEffect(() => initSessionCards(), []);

  useEffect(() => initRouter(), []);
  useModelPrices();
  // One main screen at a time, from the URL (lib/router.ts): the header's mode switch, each
  // Back and the browser's Back/Forward all go through the router, which first asks before
  // dropping unsaved card results. Settings, Help and History are overlays on top of it.
  const path = useRouter((s) => s.path);
  const overlay = useRouter((s) => s.overlay);
  const navigate = useRouter((s) => s.navigate);
  const openOverlay = useRouter((s) => s.openOverlay);
  const closeOverlay = useRouter((s) => s.closeOverlay);
  const showSettings = overlay === 'settings';
  const showHistory = overlay === 'history';
  const showHelp = overlay === 'help';
  const [settingsTab, setSettingsTab] = useState<SettingsTab>('languages');
  const [showOnboarding, setShowOnboarding] = useState(false);
  const openSettings = (tab: SettingsTab) => {
    setSettingsTab(tab);
    openOverlay('settings');
  };
  const { pendingQueue } = useSessionCards();
  const onboardingComplete = useSettingsStore((s) => s.settings.onboardingComplete);
  const openRouterApiKey = useSettingsStore((s) => s.settings.openRouterApiKey);
  const settingsLoaded = useSettingsStore((s) => s.isLoaded);
  const { today, lifetime, reset: resetUsage } = useTokenUsage();
  const sync = useAnkiSync();
  const { data: ankiConnected } = useAnkiStatus();

  // Show onboarding on first visit when no API key is configured
  // Wait until settings are loaded from server to avoid flash of onboarding
  useEffect(() => {
    if (
      settingsLoaded &&
      needsOnboarding({
        openRouterApiKey,
        onboardingComplete,
      })
    ) {
      setShowOnboarding(true);
    }
  }, [settingsLoaded, openRouterApiKey, onboardingComplete]);

  const mainRef = useRef<HTMLDivElement>(null);
  const overlayRef = useRef<HTMLDivElement>(null);
  const scrolledAway = useAutoHideHeader(mainRef, overlayRef, path);
  // A spending-breaker or access alert lives in the header block: never hide it then.
  const circuit = useCircuitStatus();
  const authDenied = useAuthDenied();
  const headerHidden = scrolledAway && !authDenied && !circuit.data?.open && !circuit.data?.refusal;

  return (
    <div className="fixed inset-0 flex overflow-hidden h-dvh">
      {/* Main Chat Area */}
      <div ref={mainRef} className="flex-1 flex flex-col min-w-0 relative">
        {/* Phones: this block floats over the top of the screen and slides up out of view while
            content scrolls down (useAutoHideHeader). It is out of flow, so hiding it resizes
            nothing; every screen's scroll area pads its top by --header-h. From sm up it is a
            normal flex child. */}
        <div
          ref={overlayRef}
          className={cn(
            'flex-shrink-0 max-sm:absolute max-sm:inset-x-0 max-sm:top-0 max-sm:z-20 max-sm:bg-background',
            'max-sm:transition-transform max-sm:duration-200 max-sm:ease-out',
            headerHidden && 'max-sm:-translate-y-full'
          )}
        >
          <UnauthorizedBanner />
          <CircuitBreakerBanner />
          <MissingKeyBanner onOpenSettings={() => openSettings('ai')} />
          <AnkiDroidBanner />
          {/* Phones: language + icons on the first row, the mode switch full width below (one row
            cannot fit a language name, two modes and the icons at 360px). */}
          <div className="flex-shrink-0">
            <header className="min-h-0 overflow-hidden sm:overflow-visible flex flex-wrap sm:flex-nowrap items-center justify-between px-3 py-2 sm:py-0 sm:h-14 border-b border-border bg-background gap-2 flex-shrink-0">
              <div className="flex items-center gap-2 sm:gap-4 min-w-0 flex-1 sm:flex-initial">
                <span className="text-xs text-muted-foreground hidden sm:inline">Language</span>
                <HeaderLanguageSelector />
              </div>
              <ModeSwitch
                mode={modeOf(path)}
                onChange={(mode) => navigate(mode === 'chat' ? '/' : '/reader')}
                className="order-last w-full sm:order-none sm:w-auto"
              />
              <div className="flex items-center sm:gap-1 flex-shrink-0 [&>button]:h-8 [&>button]:w-8 sm:[&>button]:h-9 sm:[&>button]:w-9">
                {lifetime.requestCount > 0 && (
                  <TokenDisplay today={today} lifetime={lifetime} onReset={resetUsage} />
                )}
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() => sync.mutate()}
                  disabled={sync.isPending || !ankiConnected}
                  title="Sync Anki"
                  className={ankiConnected ? '' : 'invisible'}
                >
                  <RefreshCw
                    className={`h-4 w-4 ${sync.isPending ? 'animate-spin' : ''} ${sync.isSuccess ? 'text-green-500' : ''} ${sync.isError ? 'text-destructive' : ''}`}
                  />
                </Button>
                {/* NoteTypeHealth banner renders below header */}
                {pendingQueue.length > 0 && (
                  <Button
                    variant="ghost"
                    size="icon"
                    onClick={() => openOverlay('history')}
                    title={`${pendingQueue.length} card${pendingQueue.length > 1 ? 's' : ''} queued — waiting for Anki`}
                  >
                    <AlertTriangle className="h-4 w-4 text-orange-500" />
                  </Button>
                )}
                <Button
                  variant={showHistory ? 'secondary' : 'ghost'}
                  size="icon"
                  onClick={() => (showHistory ? closeOverlay() : openOverlay('history'))}
                  title="Word history"
                >
                  <History className="h-4 w-4" />
                </Button>
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() => openOverlay('help')}
                  title="Help"
                >
                  <HelpCircle className="h-4 w-4" />
                </Button>
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() => (showSettings ? closeOverlay() : openSettings('languages'))}
                  title="Settings"
                >
                  {showSettings ? <X className="h-5 w-5" /> : <SettingsIcon className="h-5 w-5" />}
                </Button>
              </div>
            </header>
          </div>
          <NoteTypeHealth />
          <ScreenBar />
        </div>
        <ErrorBoundary>{modeOf(path) === 'reader' ? <Reader /> : <Chat />}</ErrorBoundary>
      </div>

      {/* History Sidebar - overlay on mobile, sidebar on desktop */}
      {showHistory && (
        <aside className="fixed inset-0 z-40 bg-card sm:static sm:inset-auto sm:w-72 sm:border-l sm:border-border flex flex-col">
          <div className="flex items-center justify-between px-4 py-3 border-b border-border">
            <h2 className="font-medium">Word History</h2>
            <Button variant="ghost" size="icon" className="h-7 w-7" onClick={closeOverlay}>
              <X className="h-4 w-4" />
            </Button>
          </div>
          <HistoryPanel />
        </aside>
      )}

      {/* Settings Modal */}
      {showSettings && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 sm:p-8"
          onClick={(e) => {
            if (e.target === e.currentTarget) closeOverlay();
          }}
        >
          <div className="bg-card rounded-lg shadow-lg w-full max-w-5xl border border-border flex flex-col h-[85vh]">
            <div className="flex items-center justify-between px-4 py-3 border-b border-border flex-shrink-0">
              <h2 className="font-medium">Settings</h2>
              <Button variant="ghost" size="icon" className="h-7 w-7" onClick={closeOverlay}>
                <X className="h-4 w-4" />
              </Button>
            </div>
            <Settings initialTab={settingsTab} />
          </div>
        </div>
      )}
      {showHelp && <HelpPage onClose={closeOverlay} />}
      {showOnboarding && <OnboardingModal onComplete={() => setShowOnboarding(false)} />}
    </div>
  );
}
