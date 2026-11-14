import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { cn } from '@/lib/utils';
import { textQueryKey, textsApi } from '@/lib/api/texts';
import { useSettingsStore } from '@/hooks/useSettings';
import { useLanguages } from '@/hooks/useAnki';
import { tokenizePassage } from '@/lib/tokenize';
import type { TokenizeResult } from '@/lib/tokenize';
import { checkScriptMismatch } from '@/lib/detectScript';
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
import { PageNav } from './reader/PageNav';
import { UnreadPage } from './reader/UnreadPage';
import { goToPage } from './reader/openText';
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
 *  `/reader/read` (lib/router.ts). Back is the screen bar's (components/ScreenBar.tsx).
 *  Reading shows one page of the open Text (`readerStore.textId`, `page`). */
export function Reader() {
  const queryClient = useQueryClient();
  const textId = useReaderStore((s) => s.textId);
  const page = useReaderStore((s) => s.page);
  const draft = useReaderStore((s) => s.draft);
  const path = useRouter((s) => s.path);
  const navigate = useRouter((s) => s.navigate);
  const onReadScreen = path === '/reader/read' && textId !== null;
  const view = (path.split('/')[2] ?? 'home') as ReaderView | 'read';

  // A free read of the open Text; mutations write into this cache (see openText.ts).
  const { data: text, error: textError } = useQuery({
    queryKey: textQueryKey(textId ?? ''),
    queryFn: () => textsApi.get(textId ?? ''),
    enabled: onReadScreen,
    staleTime: Infinity,
    retry: false,
    refetchOnWindowFocus: false,
  });
  const passage = text?.pages[page]?.content ?? '';
  const isReading = onReadScreen && passage.trim() !== '';
  const lookupHintSeen = useReaderStore((s) => s.lookupHintSeen);

  const storyGenerator = useStoryGenerator();

  // Known words, cards and lookups use the deck in use; the text only names its language.
  const activeDeck = useSettingsStore((s) => s.settings.defaultDeck);
  const resolveActiveLanguage = useSettingsStore((s) => s.resolveActiveLanguage);
  const leftHanded = useSettingsStore((s) => s.settings.leftHanded);
  const { data: languages } = useLanguages();

  const language = text && onReadScreen ? text.language : resolveActiveLanguage(activeDeck);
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
    glosses: text?.story?.newWords,
  });
  const lookup = useReaderLookup({ tokenized, passage, language, defaultDeck: activeDeck });

  const checked = view === 'paste' ? draft : passage;
  const mismatchWarning = useMemo(
    () =>
      checked.trim().length >= 5 ? checkScriptMismatch(checked, expectedScript, activeDeck) : null,
    [checked, expectedScript, activeDeck]
  );

  const translationMode = translation.translationMode;

  // Only pasted and photographed text is edited in place.
  const canEdit = text?.source === 'paste' || text?.source === 'photo';
  const handleEdit = () => {
    useReaderStore.getState().startEdit(passage);
    navigate('/reader/paste');
  };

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
        ? runningKnownShare(
            tokenized.tokens,
            comprehension.unknownSurfaceSet,
            comprehension.nameSurfaceSet ?? undefined
          )
        : null,
    [tokenized.tokens, comprehension.unknownSurfaceSet, comprehension.nameSurfaceSet]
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

  // The home fills the screen: tiles on top, the library takes the rest and scrolls itself.
  if (!onReadScreen && (view === 'home' || view === 'read')) {
    return (
      <div className="flex-1 flex flex-col overflow-hidden px-2 pt-3 max-sm:pt-[calc(var(--header-h,0px)+0.75rem)] sm:p-6">
        <ReaderHome />
      </div>
    );
  }

  if (!onReadScreen) {
    return (
      <div className="flex-1 flex flex-col overflow-hidden">
        <div className="flex-1 overflow-y-auto p-4 max-sm:pt-[calc(var(--header-h,0px)+1rem)] sm:p-6">
          {view === 'paste' && (
            <PassageEditor
              comprehension={comprehension}
              mismatchMessage={mismatchWarning?.message ?? null}
              deck={activeDeck}
            />
          )}
          {path === '/reader/photo' && <PhotoSource />}
          {path === '/reader/pdf' && <PdfSource />}
          {view === 'story' && (
            <div className="max-w-3xl mx-auto space-y-4">
              <StoryPanel generator={storyGenerator} />
            </div>
          )}
        </div>
      </div>
    );
  }

  if (!text) {
    return (
      <div className="flex-1 p-4 max-sm:pt-[calc(var(--header-h,0px)+1rem)] sm:p-6">
        <p
          className={cn(
            'min-h-5 text-center text-sm',
            textError ? 'text-destructive' : 'text-muted-foreground'
          )}
          role={textError ? 'alert' : undefined}
        >
          {textError instanceof Error ? textError.message : 'Loading…'}
        </p>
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
          'flex-1 overflow-y-auto px-3 py-4 max-sm:pt-[calc(var(--header-h,0px)+1rem)] sm:px-6 sm:py-6',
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
            {canEdit ? (
              <Button variant="ghost" size="sm" onClick={handleEdit}>
                Edit passage
              </Button>
            ) : (
              <span />
            )}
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
          {text.pageCount > 1 && (
            <PageNav
              page={page}
              pageCount={text.pageCount}
              onGo={(to) => goToPage(queryClient, text.id, to)}
            />
          )}
          {text.story && (
            <StoryReading
              text={text}
              deck={activeDeck}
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
          {passage.trim() === '' && <UnreadPage text={text} page={page} />}
          {isReading && (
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
          )}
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
        nameState={
          comprehension.enabled && comprehension.nameSurfaceSet && lookup.lookup
            ? {
                isName: comprehension.nameSurfaceSet.has(lookup.lookup.word.toLowerCase()),
                onToggle: () => {
                  const word = lookup.lookup?.word;
                  if (word)
                    comprehension.markName(
                      word,
                      !comprehension.nameSurfaceSet?.has(word.toLowerCase())
                    );
                },
              }
            : null
        }
      />
    </div>
  );
}
