import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { cn } from '@/lib/utils';
import { useSettingsStore } from '@/hooks/useSettings';
import { useLanguages } from '@/hooks/useAnki';
import { tokenizePassage } from '@/lib/tokenize';
import type { TokenizeResult } from '@/lib/tokenize';
import { checkScriptMismatch } from '@/lib/detectScript';
import { rootDeck } from '@/lib/languages';
import { Button } from './ui/Button';
import { useReaderStore, type ReaderView } from './reader/readerStore';
import { useRouter } from '@/lib/router';
import { useReaderTranslation } from './reader/useReaderTranslation';
import { useComprehensibility } from './reader/useComprehensibility';
import { useReaderLookup } from './reader/useReaderLookup';
import { SentenceView } from './reader/SentenceView';
import { ReaderPanel } from './reader/ReaderPanel';
import { StoryPanel } from './reader/StoryPanel';
import { ReaderHome } from './reader/ReaderHome';
import { PassageEditor } from './reader/PassageEditor';
import { PhotoSource } from './reader/PhotoSource';
import { PdfReadingNav } from './reader/PdfReadingNav';
import { PhotoCapture } from './photo/PhotoCapture';
import { PdfSource } from './pdf/PdfSource';
import { PdfPage } from './pdf/PdfPage';
import { runningKnownShare } from '@/lib/knownShare';
import { StoryReading } from './reader/StoryReading';
import { useStoryGenerator } from './reader/useStoryGenerator';
import {
  MismatchBanner,
  ComprehensibilityToggle,
  TranslationModeToggle,
} from './reader/ReaderControls';

/** The Reader's screens come from the URL: `/reader` (home), `/reader/{paste,photo,pdf,story}`,
 *  `/reader/read` (lib/router.ts). Back is the screen bar's (components/ScreenBar.tsx). */
export function Reader() {
  const passage = useReaderStore((s) => s.passage);
  const path = useRouter((s) => s.path);
  const navigate = useRouter((s) => s.navigate);
  const isReading = path === '/reader/read' && passage.trim() !== '';
  const view = (path.split('/')[2] ?? 'home') as ReaderView | 'read';

  const currentStory = useReaderStore((s) => s.currentStory);
  const lookupHintSeen = useReaderStore((s) => s.lookupHintSeen);

  const storyGenerator = useStoryGenerator();

  const settingsDeck = useSettingsStore((s) => s.settings.defaultDeck);
  // A story's `deck` is the language deck it drew on (`Bangla`); new cards still go to the
  // current deck when it sits under it (`Bangla::Immersion`), else to the story's own deck.
  const activeDeck =
    currentStory && rootDeck(settingsDeck) !== currentStory.deck ? currentStory.deck : settingsDeck;
  const resolveActiveLanguage = useSettingsStore((s) => s.resolveActiveLanguage);
  const leftHanded = useSettingsStore((s) => s.settings.leftHanded);
  const { data: languages } = useLanguages();

  const language = resolveActiveLanguage(activeDeck);
  const activeLang = languages?.find((l) => l.code === language);
  const expectedScript = activeLang?.script;

  const tokenized: TokenizeResult = useMemo(() => {
    if (!isReading || !passage) return { sentences: [], tokens: [] };
    return tokenizePassage(passage, language);
  }, [isReading, passage, language]);

  const translation = useReaderTranslation({
    passage,
    language,
    isReading,
    sentences: tokenized.sentences,
  });
  const comprehension = useComprehensibility({
    passage,
    defaultDeck: activeDeck,
    isReading,
    tokenized,
    glosses: currentStory?.newWords,
  });
  const lookup = useReaderLookup({ tokenized, passage, language, defaultDeck: activeDeck });

  const mismatchWarning = useMemo(
    () =>
      passage.trim().length >= 5 ? checkScriptMismatch(passage, expectedScript, activeDeck) : null,
    [passage, expectedScript, activeDeck]
  );

  const translationMode = translation.translationMode;

  const handleRead = () => {
    if (!passage.trim()) return;
    navigate('/reader/read');
  };

  const handleEdit = () => navigate('/reader/paste');

  // Leaving the reading view (Edit, Back, the browser's Back) closes the open lookup.
  const lookupRef = useRef(lookup);
  lookupRef.current = lookup;
  useEffect(() => {
    if (!isReading) lookupRef.current.reset();
  }, [isReading]);

  // The lookup the phone sheet was swiped down on; tapping another word opens it again.
  const [minimizedAt, setMinimizedAt] = useState<number | null | undefined>(undefined);

  // Share of running words known (repeats count), not of unique forms.
  const knownShare = useMemo(
    () =>
      comprehension.unknownSurfaceSet
        ? runningKnownShare(tokenized.tokens, comprehension.unknownSurfaceSet)
        : null,
    [tokenized.tokens, comprehension.unknownSurfaceSet]
  );

  const lookupTokenTap = lookup.handleTokenTap;
  const handleTokenTap = useCallback(
    (tokenStart: number) => {
      useReaderStore.getState().setLookupHintSeen();
      lookupTokenTap(tokenStart);
    },
    [lookupTokenTap]
  );

  // The card screens lay themselves out (their own header and scroll area).
  if (path === '/reader/photo/words' || path === '/reader/photo/exercises') {
    return <PhotoCapture mode={path === '/reader/photo/exercises' ? 'cloze' : 'vocab'} />;
  }
  if (path === '/reader/pdf/cards') return <PdfPage />;

  if (!isReading) {
    return (
      <div className="flex-1 flex flex-col overflow-hidden">
        <div className="flex-1 overflow-y-auto p-4 sm:p-6">
          {view === 'paste' && (
            <PassageEditor
              comprehension={comprehension}
              mismatchMessage={mismatchWarning?.message ?? null}
              onRead={handleRead}
            />
          )}
          {path === '/reader/photo' && <PhotoSource />}
          {path === '/reader/pdf' && <PdfSource />}
          {view === 'story' && (
            <div className="max-w-3xl mx-auto space-y-4">
              <StoryPanel generator={storyGenerator} />
            </div>
          )}
          {(view === 'home' || view === 'read') && <ReaderHome />}
        </div>
      </div>
    );
  }

  const openToken = lookup.lookup?.tokenStart ?? null;
  const panelMinimized = minimizedAt !== undefined && minimizedAt === openToken;
  const isPanelExpanded = lookup.lookup !== null && !panelMinimized;

  return (
    <div className="flex-1 flex flex-col overflow-hidden relative">
      <div
        className={cn(
          'flex-1 overflow-y-auto px-3 py-4 sm:px-6 sm:py-6',
          'md:pb-6 md:pr-[360px]',
          isPanelExpanded
            ? 'pb-[52vh]'
            : panelMinimized
              ? 'pb-16'
              : lookup.history.length > 0
                ? 'pb-14'
                : 'pb-6'
        )}
      >
        <div
          className={cn(
            translationMode === 'parallel' ? 'max-w-5xl' : 'max-w-3xl',
            'mx-auto space-y-3'
          )}
        >
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <Button variant="ghost" size="sm" onClick={handleEdit}>
              Edit passage
            </Button>
            <div className="flex items-center gap-2 flex-wrap">
              <TranslationModeToggle
                mode={translationMode}
                isLoading={translation.isTranslating}
                onChange={translation.setMode}
              />
              <ComprehensibilityToggle
                enabled={comprehension.enabled}
                isLoading={comprehension.isChecking}
                progress={comprehension.progress}
                knownShare={knownShare}
                onToggle={comprehension.toggle}
              />
            </div>
          </div>
          <PdfReadingNav passage={passage} expectedScript={expectedScript} />
          {currentStory && (
            <StoryReading
              story={currentStory}
              language={language}
              generator={storyGenerator}
              result={comprehension.result}
              knownShare={knownShare}
              isChecking={comprehension.isChecking}
            />
          )}
          {mismatchWarning && <MismatchBanner message={mismatchWarning.message} />}
          {translation.notice && (
            <div className="p-3 rounded-md bg-destructive/10 border border-destructive/20 text-sm">
              <p className="text-destructive">{translation.notice}</p>
              <Button variant="ghost" size="sm" className="mt-1" onClick={translation.retry}>
                Retry
              </Button>
            </div>
          )}
          {comprehension.notice && (
            <div className="p-3 rounded-md bg-destructive/10 border border-destructive/20 text-sm">
              <p className="text-destructive">{comprehension.notice}</p>
              <Button variant="ghost" size="sm" className="mt-1" onClick={comprehension.retry}>
                Retry
              </Button>
            </div>
          )}
          {!lookupHintSeen && (
            <p className="text-sm text-muted-foreground md:hidden">Tap any word to look it up.</p>
          )}
          <SentenceView
            passage={passage}
            tokenized={tokenized}
            activeTokenStart={lookup.lookup?.tokenStart ?? null}
            onTokenTap={handleTokenTap}
            translationMode={translationMode}
            translations={translation.translations}
            isTranslating={translation.isTranslating}
            unknownSurfaceSet={comprehension.enabled ? comprehension.unknownSurfaceSet : null}
          />
        </div>
      </div>

      <ReaderPanel
        lookup={lookup.lookup}
        history={lookup.history}
        tokenWordFor={lookup.tokenWordFor}
        isExpanded={isPanelExpanded}
        minimized={panelMinimized}
        onMinimize={() => setMinimizedAt(openToken)}
        onRestore={() => setMinimizedAt(undefined)}
        leftHanded={leftHanded}
        onClose={lookup.close}
        onHistoryTap={lookup.handleTokenTap}
        onRetryWithContext={lookup.handleRetryWithContext}
      />
    </div>
  );
}
