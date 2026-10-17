import { lazy, Suspense, useState, useEffect } from 'react';
import { Chat } from './components/Chat';
import { Settings } from './components/Settings';
import { OnboardingModal } from './components/OnboardingModal';
import { HelpPage } from './components/HelpPage';
import { PhotoCapture } from './components/photo/PhotoCapture';
import { PdfPage } from './components/pdf/PdfPage';
import { Reader } from './components/Reader';
import { HeaderDeckSelector } from './components/HeaderDeckSelector';
import { HistoryPanel } from './components/HistoryPanel';
import { NoteTypeHealth } from './components/NoteTypeHealth';
import { TokenDisplay } from './components/TokenDisplay';
import { CircuitBreakerBanner } from './components/CircuitBreakerBanner';
import { UnauthorizedBanner } from './components/UnauthorizedBanner';
import { ErrorBoundary } from './components/ErrorBoundary';
import {
  SettingsIcon,
  X,
  RefreshCw,
  History,
  AlertTriangle,
  HelpCircle,
  Camera,
  FileText,
  BookOpen,
} from 'lucide-react';
import { Button } from './components/ui/Button';
import { useSessionCards, initSessionCards } from './hooks/useSessionCards';
import { useSettingsStore } from './hooks/useSettings';
import { useTokenUsage } from './hooks/useTokenUsage';
import { useAnkiSync, useAnkiStatus } from './hooks/useAnki';
// Dev-only demo pages. `PromptPreview` can fire dozens of parallel paid streams, so
// they are neither reachable nor bundled in production: Vite folds the DEV branch away.
const demoParam = import.meta.env.DEV
  ? new URLSearchParams(window.location.search).get('demo')
  : null;
const RetryUxDemo = import.meta.env.DEV
  ? lazy(() => import('./components/RetryUxDemo').then((m) => ({ default: m.RetryUxDemo })))
  : null;
const PromptPreview = import.meta.env.DEV
  ? lazy(() => import('./components/PromptPreview').then((m) => ({ default: m.PromptPreview })))
  : null;

export default function App() {
  if (RetryUxDemo && demoParam === 'retry') {
    return (
      <Suspense fallback={null}>
        <RetryUxDemo />
      </Suspense>
    );
  }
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

function MainApp() {
  useEffect(() => initSessionCards(), []);

  const [showSettings, setShowSettings] = useState(false);
  const [showHistory, setShowHistory] = useState(false);
  const [showOnboarding, setShowOnboarding] = useState(false);
  const [showHelp, setShowHelp] = useState(false);
  const [showPhoto, setShowPhoto] = useState(() => localStorage.getItem('showPhoto') === 'true');
  const [showPdf, setShowPdf] = useState(false);
  const [showReader, setShowReader] = useState(() => localStorage.getItem('showReader') === 'true');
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

  return (
    <div className="fixed inset-0 flex overflow-hidden h-dvh">
      {/* Main Chat Area */}
      <div className="flex-1 flex flex-col min-w-0">
        <UnauthorizedBanner />
        <CircuitBreakerBanner />
        <header className="flex items-center justify-between px-3 h-12 sm:h-14 border-b border-border bg-background gap-2 flex-shrink-0">
          <div className="flex items-center gap-2 sm:gap-4 min-w-0">
            <span className="text-xs text-muted-foreground hidden sm:inline">Deck</span>
            <HeaderDeckSelector />
          </div>
          <div className="flex items-center gap-1 flex-shrink-0">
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
            <Button
              variant={showPhoto ? 'secondary' : 'ghost'}
              size="icon"
              onClick={() => {
                const next = !showPhoto;
                setShowPhoto(next);
                localStorage.setItem('showPhoto', String(next));
              }}
              title="Photo to flashcards"
            >
              <Camera className="h-4 w-4" />
            </Button>
            <Button
              variant={showPdf ? 'secondary' : 'ghost'}
              size="icon"
              onClick={() => setShowPdf((v) => !v)}
              title="PDF to flashcards"
            >
              <FileText className="h-4 w-4" />
            </Button>
            <Button
              variant={showReader ? 'secondary' : 'ghost'}
              size="icon"
              onClick={() => {
                const next = !showReader;
                setShowReader(next);
                localStorage.setItem('showReader', String(next));
              }}
              title="Reader mode"
            >
              <BookOpen className="h-4 w-4" />
            </Button>
            <Button variant="ghost" size="icon" onClick={() => setShowHelp(true)} title="Help">
              <HelpCircle className="h-4 w-4" />
            </Button>
            <Button variant="ghost" size="icon" onClick={() => setShowSettings(!showSettings)}>
              {showSettings ? <X className="h-5 w-5" /> : <SettingsIcon className="h-5 w-5" />}
            </Button>
          </div>
        </header>
        <NoteTypeHealth />
        <ErrorBoundary>
          {showReader ? (
            <Reader
              onBack={() => {
                setShowReader(false);
                localStorage.setItem('showReader', 'false');
              }}
            />
          ) : showPdf ? (
            <PdfPage onBack={() => setShowPdf(false)} />
          ) : showPhoto ? (
            <PhotoCapture
              onBack={() => {
                setShowPhoto(false);
                localStorage.setItem('showPhoto', 'false');
              }}
            />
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
          <div className="bg-card rounded-lg shadow-lg w-full max-w-5xl border border-border flex flex-col max-h-[85vh]">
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
            <Settings />
          </div>
        </div>
      )}
      {showHelp && <HelpPage onClose={() => setShowHelp(false)} />}
      {showOnboarding && <OnboardingModal onComplete={() => setShowOnboarding(false)} />}
    </div>
  );
}
