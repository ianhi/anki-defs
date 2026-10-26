import { MAIN_VIEW_STORAGE_KEY } from './lib/storage-keys';
import { lazy, Suspense, useState, useEffect, useRef } from 'react';
import { Chat } from './components/Chat';
import { Settings, type SettingsTab } from './components/Settings';
import { MissingKeyBanner } from './components/MissingKeyBanner';
import { OnboardingModal } from './components/OnboardingModal';
import { HelpPage } from './components/HelpPage';
import { PhotoCapture } from './components/photo/PhotoCapture';
import { PdfPage } from './components/pdf/PdfPage';
import { BulkHome, type BulkSource } from './components/BulkHome';
import { ModeSwitch, type Mode } from './components/ModeSwitch';
import { confirmLeave } from './lib/leaveGuard';
import { Reader } from './components/Reader';
import { HeaderDeckSelector } from './components/HeaderDeckSelector';
import { HistoryPanel } from './components/HistoryPanel';
import { NoteTypeHealth } from './components/NoteTypeHealth';
import { TokenDisplay } from './components/TokenDisplay';
import { CircuitBreakerBanner } from './components/CircuitBreakerBanner';
import { UnauthorizedBanner } from './components/UnauthorizedBanner';
import { ErrorBoundary } from './components/ErrorBoundary';
import { SettingsIcon, X, RefreshCw, History, AlertTriangle, HelpCircle } from 'lucide-react';
import { Button } from './components/ui/Button';
import { cn } from './lib/utils';
import { useSessionCards, initSessionCards } from './hooks/useSessionCards';
import { useSettingsStore } from './hooks/useSettings';
import { useTokenUsage } from './hooks/useTokenUsage';
import { useAutoHideHeader } from './hooks/useAutoHideHeader';
import { useAnkiSync, useAnkiStatus } from './hooks/useAnki';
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

  return <MainApp />;
}

function needsOnboarding(settings: {
  openRouterApiKey: string;
  onboardingComplete?: boolean;
}): boolean {
  if (settings.onboardingComplete) return false;
  return !settings.openRouterApiKey;
}

type MainView = Mode | BulkSource;

/** The mode a screen belongs to; Bulk's sources are screens inside Bulk. */
function modeOf(view: MainView): Mode {
  return view === 'chat' || view === 'reader' ? view : 'bulk';
}

/** Only the mode is remembered. Unknown or legacy values ('photo', 'pdf') land on Chat or Bulk home. */
function readMainView(): MainView {
  try {
    const v = localStorage.getItem(MAIN_VIEW_STORAGE_KEY);
    return v === 'reader' || v === 'bulk' || v === 'photo' || v === 'pdf'
      ? modeOf(v as MainView)
      : 'chat';
  } catch {
    return 'chat';
  }
}

function MainApp() {
  useEffect(() => initSessionCards(), []);

  const [showSettings, setShowSettings] = useState(false);
  const [settingsTab, setSettingsTab] = useState<SettingsTab>('languages');
  const [showHistory, setShowHistory] = useState(false);
  const [showOnboarding, setShowOnboarding] = useState(false);
  const [showHelp, setShowHelp] = useState(false);
  // One main screen at a time. The header's mode switch and each Back go through
  // `setMainView`, which first asks before dropping unsaved Bulk work.
  const [mainView, setMainViewState] = useState<MainView>(readMainView);
  const setMainView = (next: MainView) => {
    if (next === mainView || !confirmLeave()) return;
    setMainViewState(next);
    try {
      localStorage.setItem(MAIN_VIEW_STORAGE_KEY, modeOf(next));
    } catch {
      // storage unavailable (private mode): the choice just isn't remembered
    }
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
  const headerHidden = useAutoHideHeader(mainRef, mainView);

  return (
    <div className="fixed inset-0 flex overflow-hidden h-dvh">
      {/* Main Chat Area */}
      <div ref={mainRef} className="flex-1 flex flex-col min-w-0">
        <UnauthorizedBanner />
        <CircuitBreakerBanner />
        <MissingKeyBanner
          onOpenSettings={() => {
            setSettingsTab('ai');
            setShowSettings(true);
          }}
        />
        {/* Phones: deck + icons on the first row, the mode switch full width below (one row
            cannot fit a deck name, three modes and the icons at 360px). The two rows slide away
            while reading down and come back on a quick upward swipe (useAutoHideHeader); the
            0fr/1fr grid row animates the collapse. */}
        <div
          className={cn(
            'grid flex-shrink-0 transition-[grid-template-rows] duration-200 ease-out',
            headerHidden ? 'grid-rows-[0fr]' : 'grid-rows-[1fr]'
          )}
        >
          <header className="min-h-0 overflow-hidden sm:overflow-visible flex flex-wrap sm:flex-nowrap items-center justify-between px-3 py-2 sm:py-0 sm:h-14 border-b border-border bg-background gap-2 flex-shrink-0">
            <div className="flex items-center gap-2 sm:gap-4 min-w-0 flex-1 sm:flex-initial">
              <span className="text-xs text-muted-foreground hidden sm:inline">Deck</span>
              <HeaderDeckSelector />
            </div>
            <ModeSwitch
              mode={modeOf(mainView)}
              onChange={setMainView}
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
                  onClick={() => setShowHistory(true)}
                  title={`${pendingQueue.length} card${pendingQueue.length > 1 ? 's' : ''} queued — waiting for Anki`}
                >
                  <AlertTriangle className="h-4 w-4 text-orange-500" />
                </Button>
              )}
              <Button
                variant={showHistory ? 'secondary' : 'ghost'}
                size="icon"
                onClick={() => setShowHistory(!showHistory)}
                title="Word history"
              >
                <History className="h-4 w-4" />
              </Button>
              <Button variant="ghost" size="icon" onClick={() => setShowHelp(true)} title="Help">
                <HelpCircle className="h-4 w-4" />
              </Button>
              <Button
                variant="ghost"
                size="icon"
                onClick={() => {
                  setSettingsTab('languages');
                  setShowSettings(!showSettings);
                }}
              >
                {showSettings ? <X className="h-5 w-5" /> : <SettingsIcon className="h-5 w-5" />}
              </Button>
            </div>
          </header>
        </div>
        <NoteTypeHealth />
        <ErrorBoundary>
          {mainView === 'reader' ? (
            <Reader onBack={() => setMainView('chat')} />
          ) : mainView === 'pdf' ? (
            <PdfPage onBack={() => setMainView('bulk')} />
          ) : mainView === 'words' || mainView === 'exercises' ? (
            <PhotoCapture
              mode={mainView === 'exercises' ? 'cloze' : 'vocab'}
              onBack={() => setMainView('bulk')}
            />
          ) : mainView === 'bulk' ? (
            <BulkHome onSelect={setMainView} onBack={() => setMainView('chat')} />
          ) : (
            <Chat />
          )}
        </ErrorBoundary>
      </div>

      {/* History Sidebar - overlay on mobile, sidebar on desktop */}
      {showHistory && (
        <aside className="fixed inset-0 z-40 bg-card sm:static sm:inset-auto sm:w-72 sm:border-l sm:border-border flex flex-col">
          <div className="flex items-center justify-between px-4 py-3 border-b border-border">
            <h2 className="font-medium">Word History</h2>
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7"
              onClick={() => setShowHistory(false)}
            >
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
            if (e.target === e.currentTarget) setShowSettings(false);
          }}
        >
          <div className="bg-card rounded-lg shadow-lg w-full max-w-5xl border border-border flex flex-col h-[85vh]">
            <div className="flex items-center justify-between px-4 py-3 border-b border-border flex-shrink-0">
              <h2 className="font-medium">Settings</h2>
              <Button
                variant="ghost"
                size="icon"
                className="h-7 w-7"
                onClick={() => setShowSettings(false)}
              >
                <X className="h-4 w-4" />
              </Button>
            </div>
            <Settings initialTab={settingsTab} />
          </div>
        </div>
      )}
      {showHelp && <HelpPage onClose={() => setShowHelp(false)} />}
      {showOnboarding && <OnboardingModal onComplete={() => setShowOnboarding(false)} />}
    </div>
  );
}
