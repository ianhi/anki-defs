import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Loader2 } from 'lucide-react';
import { cn } from '@/lib/utils';
import { textQueryKey, textsApi } from '@/lib/api/texts';
import { useSettingsStore } from '@/hooks/useSettings';
import { useLanguages } from '@/hooks/useAnki';
import { tokenizePassage } from '@/lib/tokenize';
import { primaryLanguage, readerDeck } from '@/lib/languages';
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
import { currentPageIndex, goToPage, textCache } from './reader/openText';
import { createLogger } from '@/lib/logger';
import type { WordMarkState } from 'shared';
import { AddPagesButtons, PagesSheet } from './reader/PagesSheet';
import { AudioBar } from './reader/AudioBar';
import { TextTitle } from './reader/TextTitle';
import { TEXT_KIND_RULES } from 'shared';
import { PhotoCapture } from './photo/PhotoCapture';
import { PdfSource } from './pdf/PdfSource';
import { PdfPage } from './pdf/PdfPage';
import { runningKnownShare } from '@/lib/knownShare';
import { StoryReading } from './reader/StoryReading';
import { useStoryGenerator } from './reader/useStoryGenerator';
import {
  MismatchBanner,
  MarkerLegend,
  ComprehensibilityToggle,
  TranslationModeToggle,
} from './reader/ReaderControls';

/** The Reader's screens come from the URL: `/reader` (home), `/reader/{paste,photo,pdf,story}`,
 *  `/reader/read`, and the open Text's add/edit screens `/reader/read/{paste,photo}`
 *  (lib/router.ts). Back is the screen bar's (components/ScreenBar.tsx).
 *  Reading shows one page of the open Text (`readerStore.textId`, `page`). */
const log = createLogger('Reader');

export function Reader() {
  const queryClient = useQueryClient();
  const textId = useReaderStore((s) => s.textId);
  const pageId = useReaderStore((s) => s.pageId);
  const draft = useReaderStore((s) => s.draft);
  const path = useRouter((s) => s.path);
  const navigate = useRouter((s) => s.navigate);
  const onReadScreen = path === '/reader/read' && textId !== null;
  const segments = path.split('/');
  const view = ((segments[2] === 'read' ? segments[3] : undefined) ?? segments[2] ?? 'home') as
    | ReaderView
    | 'read';

  // A free read of the open Text; mutations write into this cache (see openText.ts).
  const { data: text, error: textError } = useQuery({
    queryKey: textQueryKey(textId ?? ''),
    queryFn: () => textsApi.get(textId ?? ''),
    enabled: onReadScreen,
    staleTime: Infinity,
    retry: false,
    refetchOnWindowFocus: false,
  });
  const pageIndex = text ? currentPageIndex(text, pageId) : 0;
  const currentPage = text?.pages[pageIndex];
  const passage = currentPage?.content ?? '';
  const isReading = onReadScreen && passage.trim() !== '';
  const lookupHintSeen = useReaderStore((s) => s.lookupHintSeen);
  const autoCheckPages = useReaderStore((s) => s.autoCheckPages);

  const storyGenerator = useStoryGenerator();

  // The text names its language; known words, cards and lookups use that language's Reader deck.
  const settings = useSettingsStore((s) => s.settings);
  const leftHanded = settings.leftHanded;
  const { data: languages } = useLanguages();

  const language = text && onReadScreen ? text.language : primaryLanguage(settings);
  const activeDeck = readerDeck(settings, language);
  const activeLang = languages?.find((l) => l.code === language);
  const expectedScript = activeLang?.script;

  const tokenized: TokenizeResult = useMemo(() => {
    if (!isReading || !passage) return { sentences: [], tokens: [] };
    return tokenizePassage(passage, language);
  }, [isReading, passage, language]);

  const translation = useReaderTranslation({
    textId: onReadScreen ? textId : null,
    page: currentPage,
    passage,
    language,
    isReading,
    sentences: tokenized.sentences,
  });
  const comprehension = useComprehensibility({
    passage,
    deck: activeDeck,
    isReading,
    tokenized,
    glosses: text?.story?.newWords,
  });
  const lookup = useReaderLookup({ tokenized, passage, language, deck: activeDeck });

  const checked = view === 'paste' ? draft : passage;
  const mismatchWarning = useMemo(
    () =>
      checked.trim().length >= 5 ? checkScriptMismatch(checked, expectedScript, activeDeck) : null,
    [checked, expectedScript, activeDeck]
  );

  const translationMode = translation.translationMode;

  const rules = text ? TEXT_KIND_RULES[text.kind] : null;
  const canEdit = (rules?.editPages ?? false) && passage.trim() !== '';
  const handleEdit = () => {
    if (!currentPage) return;
    useReaderStore.getState().startEdit(currentPage.id, passage);
    navigate('/reader/read/paste');
  };
  const [pagesOpen, setPagesOpen] = useState(false);

  // Another page starts at its top (Next from the end of a page included).
  const scrollRef = useRef<HTMLDivElement>(null);
  const shownPageId = currentPage?.id;
  useEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = 0;
  }, [shownPageId]);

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

  // Word marks: a looked-up word, then an added one, keeps its mark in this Text (free).
  const marks = text?.marks;
  const markState = useMemo(() => new Map((marks ?? []).map((m) => [m.surface, m.state])), [marks]);
  // Read through a ref, so a new mark does not change the tap handler (every token re-renders
  // when it does).
  const markStateRef = useRef(markState);
  markStateRef.current = markState;
  const openId = text?.id;
  const markWord = useCallback(
    (surface: string, state: WordMarkState) => {
      const key = surface.toLowerCase();
      const had = markStateRef.current.get(key);
      if (!openId || had === state || had === 'added') return;
      textsApi
        .putMark(openId, key, state)
        .then((mark) => textCache.mark(queryClient, openId, mark))
        .catch((err: unknown) => log.error('Could not save the word mark', err));
    },
    [openId, queryClient]
  );

  const lookupTokenTap = lookup.handleTokenTap;
  const tokenWordFor = lookup.tokenWordFor;
  const handleTokenTap = useCallback(
    (tokenStart: number) => {
      useReaderStore.getState().setLookupHintSeen();
      lookupTokenTap(tokenStart);
      markWord(tokenWordFor(tokenStart), 'lookedUp');
    },
    [lookupTokenTap, tokenWordFor, markWord]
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
              language={language}
            />
          )}
          {(path === '/reader/photo' || path === '/reader/read/photo') && <PhotoSource />}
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

  const showPageNav = text.pages.length > 1 || (rules?.addPages ?? false);
  const pageNav = showPageNav && (
    <PageNav
      page={pageIndex}
      pageCount={text.pages.length}
      onGo={(to) => {
        const target = text.pages[to];
        if (target) goToPage(queryClient, text.id, target.id);
      }}
      onPages={rules?.addPages ? () => setPagesOpen(true) : undefined}
    />
  );

  const openToken = lookup.lookup?.tokenStart ?? null;
  const panelMinimized = minimizedAt !== undefined && minimizedAt === openToken;
  const isPanelExpanded = lookup.lookup !== null && !panelMinimized;

  return (
    <div className="flex-1 flex flex-col overflow-hidden relative">
      <div
        ref={scrollRef}
        className={cn(
          'flex-1 overflow-y-auto px-3 py-4 max-sm:pt-[calc(var(--header-h,0px)+1rem)] sm:px-6 sm:py-6',
          // Phones: clear of whatever the lookup panel covers (measured in ReaderPanel).
          'pb-[calc(var(--reader-panel-h,0px)+1.5rem)] md:pb-6 md:pr-[360px]'
        )}
      >
        <div
          className={cn(
            translationMode === 'parallel' ? 'max-w-5xl' : 'max-w-3xl',
            'mx-auto space-y-3'
          )}
        >
          {!text.story && <TextTitle text={text} />}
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
          {pageNav}
          {currentPage && <AudioBar text={text} page={currentPage} />}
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
          {translation.error ? (
            <div className="p-3 rounded-md bg-destructive/10 border border-destructive/20 text-sm">
              <p className="text-destructive">{translation.error}</p>
              <Button variant="ghost" size="sm" className="mt-1" onClick={translation.translate}>
                Retry
              </Button>
            </div>
          ) : (
            isReading &&
            translation.canTranslate && (
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  disabled={translation.isTranslating || translation.blocked !== null}
                  onClick={translation.translate}
                >
                  {translation.isTranslating && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                  Translate page (1 AI call)
                </Button>
                {translation.blocked && (
                  <span className="text-xs text-muted-foreground">{translation.blocked}</span>
                )}
              </div>
            )
          )}
          {comprehension.awaitingTap && (
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <Button size="sm" variant="outline" onClick={comprehension.checkPage}>
                Highlight unknown on this page
                <span className="ml-1 font-normal opacity-80">· may use AI</span>
              </Button>
              <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <input
                  type="checkbox"
                  checked={autoCheckPages}
                  onChange={(e) => useReaderStore.getState().setAutoCheckPages(e.target.checked)}
                />
                Every new page by itself
              </label>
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
          {currentPage && passage.trim() === '' && (
            <UnreadPage key={currentPage.id} text={text} page={currentPage} />
          )}
          {isReading && <MarkerLegend />}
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
              marks={markState}
            />
          )}
          {/* The end of a page offers the next one, so reading never needs a scroll back up. */}
          {text.pages.length > 1 && <div className="pt-4">{pageNav}</div>}
          {/* The end of the last page is where more pages are added. */}
          {isReading && rules?.addPages && currentPage?.id === text.pages.at(-1)?.id && (
            <div className="mt-2 space-y-2 rounded-md border border-dashed border-border p-3">
              <p className="text-sm text-muted-foreground">More of this text? Add pages.</p>
              <AddPagesButtons text={text} />
            </div>
          )}
        </div>
      </div>

      {pagesOpen && currentPage && (
        <PagesSheet
          text={text}
          currentPageId={currentPage.id}
          onClose={() => setPagesOpen(false)}
        />
      )}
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
        onCardAdded={(surface) => markWord(surface, 'added')}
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
