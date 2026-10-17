import { useMemo } from 'react';
import { BookOpen } from 'lucide-react';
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
import { StoryLibrary } from './reader/StoryLibrary';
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
  const setPassage = useReaderStore((s) => s.setPassage);
  const setIsReading = useReaderStore((s) => s.setIsReading);

  const currentStory = useReaderStore((s) => s.currentStory);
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
    setIsReading(false);
  };

  if (!isReading) {
    return (
      <div className="flex-1 flex flex-col overflow-hidden">
        <div className="flex-1 overflow-y-auto p-4 sm:p-6">
          <div className="max-w-3xl mx-auto space-y-4">
            <StoryPanel generator={storyGenerator} />
            <StoryLibrary />
            <div className="flex items-center gap-2 text-muted-foreground">
              <BookOpen className="h-4 w-4" />
              <span className="text-sm">
                Paste a passage in your target language, then tap any word for a definition.
              </span>
            </div>
            {comprehension.enabled && (
              // Reserved line: appears when the user switches the feature on, so
              // filling it later never moves the text below.
              <div className="flex min-h-7 items-center gap-2 text-xs text-muted-foreground">
                {comprehension.pendingIndexCalls !== null && (
                  <>
                    <span>Deck index not built ({comprehension.pendingIndexCalls} AI calls)</span>
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={comprehension.isChecking}
                      onClick={() => comprehension.startCheck(true)}
                    >
                      Build index
                    </Button>
                  </>
                )}
              </div>
            )}
            {mismatchWarning && <MismatchBanner message={mismatchWarning.message} />}
            <textarea
              value={passage}
              onChange={(e) => setPassage(e.target.value)}
              placeholder="Paste text here…"
              className="w-full min-h-[40vh] p-3 rounded-md border border-input bg-background text-base leading-relaxed resize-y focus:outline-none focus:ring-2 focus:ring-ring"
            />
            <div className="flex items-center justify-between gap-2">
              <Button variant="ghost" size="sm" onClick={onBack}>
                Back
              </Button>
              <div className="flex items-center gap-2">
                {passage && (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => setPassage('')}
                    title="Clear passage"
                  >
                    Clear
                  </Button>
                )}
                <Button onClick={handleRead} disabled={!passage.trim()} size="sm">
                  Read
                </Button>
              </div>
            </div>
          </div>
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
          isPanelExpanded ? 'pb-[52vh] md:pb-6 md:pr-[360px]' : 'pb-24 md:pb-6 md:pr-[360px]'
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
                result={comprehension.result}
                onToggle={comprehension.toggle}
              />
            </div>
            <Button variant="ghost" size="sm" onClick={onBack}>
              Back
            </Button>
          </div>
          {currentStory && (
            <StoryReading
              story={currentStory}
              language={language}
              generator={storyGenerator}
              result={comprehension.result}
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
          <SentenceView
            passage={passage}
            tokenized={tokenized}
            activeTokenStart={lookup.lookup?.tokenStart ?? null}
            onTokenTap={lookup.handleTokenTap}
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
