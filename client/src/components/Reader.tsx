import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type React from 'react';
import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import Markdown from 'react-markdown';
import { Loader2, X, BookOpen, AlertTriangle } from 'lucide-react';
import type { CardPreview as CardPreviewType } from 'shared';
import { chatApi } from '@/lib/api';
import { createLogger } from '@/lib/logger';
import { cn } from '@/lib/utils';
import { READER_STORAGE_KEY } from '@/lib/storage-keys';
import { useSettingsStore } from '@/hooks/useSettings';
import { useSessionCards } from '@/hooks/useSessionCards';
import { useLanguages } from '@/hooks/useAnki';
import { tokenizePassage, capSentenceAroundToken } from '@/lib/tokenize';
import type { TokenizeResult } from '@/lib/tokenize';
import { checkScriptMismatch } from '@/lib/detectScript';
import { Button } from './ui/Button';
import { CardPreview } from './CardPreview';

const log = createLogger('Reader');

interface ReaderPersistedState {
  passage: string;
  isReading: boolean;
}

interface ReaderStore extends ReaderPersistedState {
  setPassage: (p: string) => void;
  setIsReading: (r: boolean) => void;
  reset: () => void;
}

// Default test passage so the textarea isn't empty on first load.
// Real Bangla Wikipedia text — confirmed to tokenize correctly (verified
// in tokenize.test.ts and against তথা at index 60).
const DEFAULT_TEST_PASSAGE =
  'চর্যাপদ বাংলা ভাষার প্রাচীনতম কাব্য তথা সাহিত্য নিদর্শন। নব্য ভারতীয় আর্যভাষারও প্রাচীনতম রচনা এটি। খ্রিস্টীয় দশম থেকে দ্বাদশ শতাব্দীর মধ্যবর্তী সময়ে রচিত এই গীতিপদাবলির রচয়িতারা ছিলেন সহজিয়া বৌদ্ধ সিদ্ধাচার্যগণ। চর্যার রচনার সঠিক সময়কাল নিয়ে ইতিহাস গবেষকদের মধ্যে মতবিরোধ আছে। বৌদ্ধ ধর্মের গূঢ় অর্থ সাংকেতিক রূপের আশ্রয়ে ব্যাখ্যার উদ্দেশ্যেই তাঁরা পদগুলি রচনা করেছিলেন। বাংলা সাধন সংগীতের শাখাটির সূত্রপাতও এই চর্যাপদ থেকেই হয়। এই বিবেচনায় এটি ধর্মগ্রন্থজাতীয় রচনা। একই সঙ্গে সমকালীন বাংলার সামাজিক ও প্রাকৃতিক চিত্রাবলি এই পদগুলিতে উজ্জ্বল। এর সাহিত্যগুণ আজও চিত্তাকর্ষক।';

const useReaderStore = create<ReaderStore>()(
  persist(
    (set) => ({
      passage: DEFAULT_TEST_PASSAGE,
      isReading: false,
      setPassage: (passage) => set({ passage }),
      setIsReading: (isReading) => set({ isReading }),
      reset: () => set({ passage: '', isReading: false }),
    }),
    {
      name: READER_STORAGE_KEY,
      partialize: (state): ReaderPersistedState => ({
        passage: state.passage,
        isReading: state.isReading,
      }),
    }
  )
);

interface LookupState {
  /** Absolute char start of the tapped token (acts as a stable key + cache key). */
  tokenStart: number;
  /** Word displayed in the header of the panel. */
  word: string;
  /** Streaming assistant text (markdown). */
  text: string;
  cardPreviews: CardPreviewType[];
  error: string | null;
  isStreaming: boolean;
}

const HISTORY_LIMIT = 20;

interface ReaderProps {
  onBack: () => void;
}

export function Reader({ onBack }: ReaderProps) {
  const passage = useReaderStore((s) => s.passage);
  const isReading = useReaderStore((s) => s.isReading);
  const setPassage = useReaderStore((s) => s.setPassage);
  const setIsReading = useReaderStore((s) => s.setIsReading);

  const defaultDeck = useSettingsStore((s) => s.settings.defaultDeck);
  const resolveDeckLanguage = useSettingsStore((s) => s.resolveDeckLanguage);
  const leftHanded = useSettingsStore((s) => s.settings.leftHanded);
  const { data: languages } = useLanguages();

  const language = resolveDeckLanguage(defaultDeck);
  const activeLang = languages?.find((l) => l.code === language);
  const expectedScript = activeLang?.script;

  const [lookup, setLookup] = useState<LookupState | null>(null);
  // Cache of completed lookups, keyed by tokenStart. Re-tapping the same
  // word in the same passage skips the API call entirely. Cleared on
  // passage edit.
  const cacheRef = useRef<Map<number, LookupState>>(new Map());
  // History of word lookups, newest first. Each entry is the tokenStart key
  // (which can be resolved back to a token + cached result).
  const [history, setHistory] = useState<number[]>([]);
  const controllerRef = useRef<AbortController | null>(null);

  // Tokenize when entering reading mode (or when passage / language changes).
  const tokenized: TokenizeResult = useMemo(() => {
    if (!isReading || !passage) return { sentences: [], tokens: [] };
    return tokenizePassage(passage, language);
  }, [isReading, passage, language]);

  // Script-mismatch warning (memoized — passage is the heavy input).
  const mismatchWarning = useMemo(
    () =>
      passage.trim().length >= 5 ? checkScriptMismatch(passage, expectedScript, defaultDeck) : null,
    [passage, expectedScript, defaultDeck]
  );

  // Abort any in-flight stream when leaving Reader.
  useEffect(() => {
    return () => {
      controllerRef.current?.abort();
    };
  }, []);

  const handleRead = () => {
    if (!passage.trim()) return;
    setIsReading(true);
  };

  const handleEdit = () => {
    controllerRef.current?.abort();
    controllerRef.current = null;
    setLookup(null);
    cacheRef.current.clear();
    setHistory([]);
    setIsReading(false);
  };

  const pushHistory = useCallback((tokenStart: number) => {
    setHistory((prev) => {
      const next = prev.filter((t) => t !== tokenStart);
      next.unshift(tokenStart);
      return next.slice(0, HISTORY_LIMIT);
    });
  }, []);

  const runLookup = useCallback(
    async (tokenStart: number, word: string, sentence: string, userContext?: string) => {
      controllerRef.current?.abort();
      const controller = new AbortController();
      controllerRef.current = controller;

      const initial: LookupState = {
        tokenStart,
        word,
        text: '',
        cardPreviews: [],
        error: null,
        isStreaming: true,
      };
      setLookup(initial);
      pushHistory(tokenStart);

      let final: LookupState = initial;
      try {
        for await (const event of chatApi.stream(
          sentence,
          defaultDeck,
          [word],
          userContext,
          undefined,
          controller.signal
        )) {
          switch (event.type) {
            case 'text':
              setLookup((prev) => {
                if (!prev || prev.tokenStart !== tokenStart) return prev;
                final = { ...prev, text: event.data };
                return final;
              });
              break;
            case 'card_preview':
              setLookup((prev) => {
                if (!prev || prev.tokenStart !== tokenStart) return prev;
                final = { ...prev, cardPreviews: [...prev.cardPreviews, event.data] };
                return final;
              });
              break;
            case 'error':
              setLookup((prev) => {
                if (!prev || prev.tokenStart !== tokenStart) return prev;
                final = { ...prev, error: event.data };
                return final;
              });
              break;
          }
        }
      } catch (err) {
        if (err instanceof Error && err.name === 'AbortError') return;
        const msg = err instanceof Error ? err.message : 'An error occurred';
        log.error('Lookup failed:', err);
        setLookup((prev) => {
          if (!prev || prev.tokenStart !== tokenStart) return prev;
          final = { ...prev, error: msg };
          return final;
        });
      } finally {
        if (controllerRef.current === controller) {
          controllerRef.current = null;
        }
        setLookup((prev) => {
          if (!prev || prev.tokenStart !== tokenStart) return prev;
          final = { ...prev, isStreaming: false };
          return final;
        });
        // Cache only successful lookups (no error). userContext means a
        // retry-with-context; don't overwrite the base cache entry with the
        // retried result either way — cache the retry result, future taps
        // will hit it.
        if (final.error === null) {
          cacheRef.current.set(tokenStart, { ...final, isStreaming: false });
        }
      }
    },
    [defaultDeck, pushHistory]
  );

  const handleTokenTap = useCallback(
    (tokenStart: number) => {
      const cached = cacheRef.current.get(tokenStart);
      if (cached) {
        // Instant — no API call. Just show the cached result and update history.
        controllerRef.current?.abort();
        controllerRef.current = null;
        setLookup(cached);
        pushHistory(tokenStart);
        return;
      }
      const token = tokenized.tokens.find((t) => t.start === tokenStart);
      if (!token) return;
      const sentence = tokenized.sentences[token.sentenceIndex];
      const sentenceText = sentence ? capSentenceAroundToken(passage, sentence, token) : token.text;
      void runLookup(token.start, token.text, sentenceText);
    },
    [tokenized, passage, runLookup, pushHistory]
  );

  const handleHistoryTap = useCallback(
    (tokenStart: number) => {
      // Same as token tap, but always uses the cache (history entries
      // always have a cached result).
      handleTokenTap(tokenStart);
    },
    [handleTokenTap]
  );

  const handleRetryWithContext = useCallback(
    (_assistantMsgId: string, context: string) => {
      if (!lookup) return;
      const token = tokenized.tokens.find((t) => t.start === lookup.tokenStart);
      if (!token) return;
      const sentence = tokenized.sentences[token.sentenceIndex];
      const sentenceText = sentence ? capSentenceAroundToken(passage, sentence, token) : token.text;
      // Bypass cache on retry.
      cacheRef.current.delete(token.start);
      void runLookup(token.start, token.text, sentenceText, context);
    },
    [lookup, tokenized, passage, runLookup]
  );

  // Resolve a tokenStart to a display label for history chips. Prefer the
  // live token (handles passages that change), fall back to the cached word.
  const tokenWordFor = useCallback(
    (tokenStart: number): string => {
      const tok = tokenized.tokens.find((t) => t.start === tokenStart);
      if (tok) return tok.text;
      return cacheRef.current.get(tokenStart)?.word ?? '?';
    },
    [tokenized]
  );

  if (!isReading) {
    return (
      <div className="flex-1 flex flex-col overflow-hidden">
        <div className="flex-1 overflow-y-auto p-4 sm:p-6">
          <div className="max-w-3xl mx-auto space-y-4">
            <div className="flex items-center gap-2 text-muted-foreground">
              <BookOpen className="h-4 w-4" />
              <span className="text-sm">
                Paste a passage in your target language, then tap any word for a definition.
              </span>
            </div>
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

  // Sheet expanded when a lookup is active; collapsed otherwise so the
  // bottom of the passage stays tappable on mobile.
  const isPanelExpanded = lookup !== null;

  return (
    <div className="flex-1 flex flex-col overflow-hidden relative">
      <div
        className={cn(
          'flex-1 overflow-y-auto px-3 py-4 sm:px-6 sm:py-6',
          // Reserve bottom space only when the sheet is expanded so collapsed
          // state doesn't gate the lower text from being tapped.
          isPanelExpanded ? 'pb-[52vh] md:pb-6 md:pr-[360px]' : 'pb-24 md:pb-6 md:pr-[360px]'
        )}
      >
        <div className="max-w-3xl mx-auto space-y-3">
          <div className="flex items-center justify-between">
            <Button variant="ghost" size="sm" onClick={handleEdit}>
              Edit passage
            </Button>
            <Button variant="ghost" size="sm" onClick={onBack}>
              Back
            </Button>
          </div>
          {mismatchWarning && <MismatchBanner message={mismatchWarning.message} />}
          <TokenizedView
            passage={passage}
            tokenized={tokenized}
            activeTokenStart={lookup?.tokenStart ?? null}
            onTokenTap={handleTokenTap}
          />
        </div>
      </div>

      <DefinitionPanel
        lookup={lookup}
        history={history}
        tokenWordFor={tokenWordFor}
        isExpanded={isPanelExpanded}
        leftHanded={leftHanded}
        onClose={() => {
          controllerRef.current?.abort();
          controllerRef.current = null;
          setLookup(null);
        }}
        onHistoryTap={handleHistoryTap}
        onRetryWithContext={handleRetryWithContext}
      />
    </div>
  );
}

function MismatchBanner({ message }: { message: string }) {
  return (
    <div className="flex items-start gap-2 p-3 rounded-md bg-yellow-50 dark:bg-yellow-500/10 border border-yellow-300 dark:border-yellow-500/30">
      <AlertTriangle className="h-4 w-4 text-yellow-700 dark:text-yellow-400 flex-shrink-0 mt-0.5" />
      <p className="text-sm text-yellow-900 dark:text-yellow-200 leading-snug">{message}</p>
    </div>
  );
}

interface TokenizedViewProps {
  passage: string;
  tokenized: TokenizeResult;
  activeTokenStart: number | null;
  onTokenTap: (tokenStart: number) => void;
}

function TokenizedView({ passage, tokenized, activeTokenStart, onTokenTap }: TokenizedViewProps) {
  const sessionCards = useSessionCards();
  const addedWords = useMemo(
    () => sessionCards.getWordsByLemma(),
    [sessionCards.cards, sessionCards.pendingQueue] // eslint-disable-line react-hooks/exhaustive-deps
  );
  // TEMP DEBUG: shows last-tapped token directly on the page so we can
  // verify whether onClick is reaching us without needing DevTools.
  const [debugTap, setDebugTap] = useState<string>('(none yet)');

  const nodes: React.ReactNode[] = [];
  let cursor = 0;
  for (let i = 0; i < tokenized.tokens.length; i++) {
    const tok = tokenized.tokens[i];
    if (!tok) continue;
    if (tok.start > cursor) {
      nodes.push(<span key={`gap-${cursor}`}>{passage.slice(cursor, tok.start)}</span>);
    }
    const isActive = activeTokenStart === tok.start;
    const isAdded = addedWords.has(tok.text.toLowerCase().trim());
    nodes.push(
      <span
        key={`tok-${tok.start}`}
        role="button"
        tabIndex={0}
        data-tok-start={tok.start}
        data-tok-text={tok.text}
        onClick={(e) => {
          console.log('[Reader] token click', { start: tok.start, text: tok.text });
          setDebugTap(`${tok.text} @${tok.start} (${new Date().toLocaleTimeString()})`);
          e.stopPropagation();
          onTokenTap(tok.start);
        }}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            onTokenTap(tok.start);
          }
        }}
        style={{ display: 'inline-block', verticalAlign: 'baseline' }}
        className={cn(
          // inline-block (set via style for high specificity) guarantees a
          // real layout box that Firefox can hit-test. Bare inline spans
          // with short Indic-script content sometimes fail hit-tests.
          'rounded px-1 py-0.5 -my-0.5 transition-colors cursor-pointer',
          'hover:bg-yellow-100 dark:hover:bg-yellow-500/20 focus:outline-none focus-visible:ring-2 focus-visible:ring-ring',
          isActive && 'bg-yellow-200 dark:bg-yellow-500/30',
          isAdded &&
            !isActive &&
            'underline decoration-dotted decoration-muted-foreground/60 underline-offset-4'
        )}
      >
        {tok.text}
      </span>
    );
    cursor = tok.end;
  }
  if (cursor < passage.length) {
    nodes.push(<span key={`gap-${cursor}`}>{passage.slice(cursor)}</span>);
  }

  return (
    <>
      <div className="sticky top-0 z-10 bg-yellow-100 dark:bg-yellow-500/20 border border-yellow-400 dark:border-yellow-500/40 rounded px-2 py-1 text-xs font-mono">
        DEBUG last tap: <span data-testid="debug-tap">{debugTap}</span>
      </div>
      <div className="whitespace-pre-wrap break-words text-lg leading-relaxed text-foreground">
        {nodes}
      </div>
    </>
  );
}

interface DefinitionPanelProps {
  lookup: LookupState | null;
  history: number[];
  tokenWordFor: (tokenStart: number) => string;
  isExpanded: boolean;
  leftHanded: boolean;
  onClose: () => void;
  onHistoryTap: (tokenStart: number) => void;
  onRetryWithContext: (assistantMsgId: string, context: string) => void;
}

function DefinitionPanel({
  lookup,
  history,
  tokenWordFor,
  isExpanded,
  leftHanded,
  onClose,
  onHistoryTap,
  onRetryWithContext,
}: DefinitionPanelProps) {
  // Collapsed: ~h-20 (just header + history strip). Expanded: ~h-[50vh]
  // mobile / sidebar desktop. Always mounted, but the collapsed height is
  // small enough that the lower passage stays tappable.
  return (
    <aside
      className={cn(
        'fixed inset-x-0 bottom-0 bg-card border-t border-border z-30 flex flex-col',
        'md:left-auto md:right-0 md:top-12 sm:md:top-14 md:bottom-0 md:w-[360px] md:border-l md:border-t-0',
        // Mobile height switches on expand state. Desktop is always full height.
        isExpanded ? 'h-[50vh] md:h-auto' : 'h-auto md:h-auto'
      )}
      aria-label="Definition panel"
    >
      <div
        className={cn(
          'flex items-center justify-between px-3 py-2 border-b border-border flex-shrink-0',
          leftHanded ? 'flex-row-reverse' : 'flex-row'
        )}
      >
        <div className="flex items-center gap-2 min-w-0">
          <BookOpen className="h-4 w-4 text-muted-foreground flex-shrink-0" />
          <span className="text-sm font-medium truncate">
            {lookup?.word ?? 'Tap a word to look it up'}
          </span>
          {lookup?.isStreaming && (
            <Loader2 className="h-3 w-3 animate-spin text-muted-foreground flex-shrink-0" />
          )}
        </div>
        {lookup && (
          <Button variant="ghost" size="icon" className="h-7 w-7" onClick={onClose} title="Close">
            <X className="h-4 w-4" />
          </Button>
        )}
      </div>

      {history.length > 0 && (
        <div className="flex-shrink-0 px-2 py-1.5 border-b border-border overflow-x-auto">
          <div className="flex items-center gap-1.5 whitespace-nowrap">
            <span className="text-xs text-muted-foreground flex-shrink-0 pr-1">Recent:</span>
            {history.map((ts) => {
              const isCurrent = lookup?.tokenStart === ts;
              return (
                <button
                  key={ts}
                  type="button"
                  onClick={() => onHistoryTap(ts)}
                  className={cn(
                    'text-xs px-2 py-0.5 rounded-full border transition-colors flex-shrink-0',
                    isCurrent
                      ? 'bg-yellow-200 dark:bg-yellow-500/30 border-yellow-400 dark:border-yellow-500/50'
                      : 'bg-muted hover:bg-muted/70 border-border'
                  )}
                >
                  {tokenWordFor(ts)}
                </button>
              );
            })}
          </div>
        </div>
      )}

      {isExpanded && (
        <div className="flex-1 overflow-y-auto px-3 py-3 space-y-3">
          {!lookup ? (
            <p className="text-sm text-muted-foreground italic">
              Tap a word in the passage to see its definition here.
            </p>
          ) : (
            <>
              {lookup.text && (
                <div className="prose prose-sm dark:prose-invert max-w-none text-sm leading-relaxed">
                  <Markdown>{lookup.text}</Markdown>
                </div>
              )}
              {lookup.cardPreviews.map((preview, idx) => (
                <CardPreview
                  key={`${lookup.tokenStart}-${preview.word}-${idx}`}
                  preview={preview}
                  assistantMsgId={`reader-${lookup.tokenStart}`}
                  onRetryWithContext={onRetryWithContext}
                />
              ))}
              {lookup.error && (
                <div className="p-3 rounded bg-destructive/10 border border-destructive/20">
                  <p className="text-sm text-destructive">{lookup.error}</p>
                </div>
              )}
              {lookup.isStreaming && !lookup.text && lookup.cardPreviews.length === 0 && (
                <div className="flex items-center gap-2 text-sm text-muted-foreground">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <span>Looking up…</span>
                </div>
              )}
            </>
          )}
        </div>
      )}
    </aside>
  );
}
