import { useCallback, useMemo } from 'react';
import { cn } from '@/lib/utils';
import { useSettingsStore } from '@/hooks/useSettings';
import { useLanguages } from '@/hooks/useAnki';
import { tokenizePassage } from '@/lib/tokenize';
import type { TokenizeResult } from '@/lib/tokenize';
import { checkScriptMismatch } from '@/lib/detectScript';
import { rootDeck } from '@/lib/languages';
import { Button } from './ui/Button';
import { useReaderStore } from './reader/readerStore';
import { useReaderTranslation } from './reader/useReaderTranslation';
import { useComprehensibility } from './reader/useComprehensibility';
import { useReaderLookup } from './reader/useReaderLookup';
import { SentenceView } from './reader/SentenceView';
import { ReaderPanel } from './reader/ReaderPanel';
import { StoryPanel } from './reader/StoryPanel';
import { ReaderHome } from './reader/ReaderHome';
import { PassageEditor } from './reader/PassageEditor';
import { PhotoPassage } from './reader/PhotoPassage';
import { runningKnownShare } from '@/lib/knownShare';
import { StoryReading } from './reader/StoryReading';
import { useStoryGenerator } from './reader/useStoryGenerator';
import {
  MismatchBanner,
  ComprehensibilityToggle,
  TranslationModeToggle,
} from './reader/ReaderControls';

interface ReaderProps {
  onBack: () => void;
}

export function Reader({ onBack }: ReaderProps) {
  const passage = useReaderStore((s) => s.passage);
  const isReading = useReaderStore((s) => s.isReading);
  const setIsReading = useReaderStore((s) => s.setIsReading);
  const view = useReaderStore((s) => s.view);
  const setView = useReaderStore((s) => s.setView);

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
    setIsReading(true);
  };

  const handleEdit = () => {
    lookup.reset();
    setView('paste');
    setIsReading(false);
  };

  // Back from the reading view returns to the Reader home, not to the chat.
  const handleReadingBack = () => {
    lookup.reset();
    setView('home');
    setIsReading(false);
  };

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
          {view === 'photo' && <PhotoPassage />}
          {view === 'story' && (
            <div className="max-w-3xl mx-auto space-y-4">
              <StoryPanel generator={storyGenerator} />
              <Button variant="ghost" size="sm" onClick={() => setView('home')}>
                Back
              </Button>
            </div>
          )}
          {view === 'home' && <ReaderHome onBack={onBack} />}
        </div>
      </div>
    );
  }

  const isPanelExpanded = lookup.lookup !== null;

  return (
    <div className="flex-1 flex flex-col overflow-hidden relative">
      <div
        className={cn(
          'flex-1 overflow-y-auto px-3 py-4 sm:px-6 sm:py-6',
          'md:pb-6 md:pr-[360px]',
          isPanelExpanded ? 'pb-[52vh]' : lookup.history.length > 0 ? 'pb-14' : 'pb-6'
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
            <Button variant="ghost" size="sm" onClick={handleReadingBack}>
              Back
            </Button>
          </div>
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
        leftHanded={leftHanded}
        onClose={lookup.close}
        onHistoryTap={lookup.handleTokenTap}
        onRetryWithContext={lookup.handleRetryWithContext}
      />
    </div>
  );
}
