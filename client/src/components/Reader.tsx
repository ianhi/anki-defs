import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type React from 'react';
import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import Markdown from 'react-markdown';
import { Loader2, X, BookOpen } from 'lucide-react';
import type { CardPreview as CardPreviewType } from 'shared';
import { chatApi } from '@/lib/api';
import { createLogger } from '@/lib/logger';
import { cn } from '@/lib/utils';
import { READER_STORAGE_KEY } from '@/lib/storage-keys';
import { useSettingsStore } from '@/hooks/useSettings';
import { useSessionCards } from '@/hooks/useSessionCards';
import { tokenizePassage, capSentenceAroundToken } from '@/lib/tokenize';
import type { TokenizeResult } from '@/lib/tokenize';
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

const useReaderStore = create<ReaderStore>()(
  persist(
    (set) => ({
      passage: '',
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
  /** Absolute char start of the tapped token (acts as a stable key). */
  tokenStart: number;
  /** Word displayed in the header of the panel. */
  word: string;
  /** Streaming assistant text (markdown). */
  text: string;
  cardPreviews: CardPreviewType[];
  error: string | null;
  isStreaming: boolean;
}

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

  const language = resolveDeckLanguage(defaultDeck);

  const [lookup, setLookup] = useState<LookupState | null>(null);
  const controllerRef = useRef<AbortController | null>(null);

  // Tokenize when entering reading mode (or when passage / language changes).
  const tokenized: TokenizeResult = useMemo(() => {
    if (!isReading || !passage) return { sentences: [], tokens: [] };
    return tokenizePassage(passage, language);
  }, [isReading, passage, language]);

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
    setIsReading(false);
  };

  const lookupWord = useCallback(
    async (tokenStart: number, word: string, sentence: string) => {
      // Abort any in-flight stream — tap-while-streaming aborts old one.
      controllerRef.current?.abort();
      const controller = new AbortController();
      controllerRef.current = controller;

      setLookup({
        tokenStart,
        word,
        text: '',
        cardPreviews: [],
        error: null,
        isStreaming: true,
      });

      try {
        for await (const event of chatApi.stream(
          sentence,
          defaultDeck,
          [word],
          undefined,
          undefined,
          controller.signal
        )) {
          switch (event.type) {
            case 'text':
              setLookup((prev) => (prev ? { ...prev, text: event.data } : prev));
              break;
            case 'card_preview':
              setLookup((prev) =>
                prev ? { ...prev, cardPreviews: [...prev.cardPreviews, event.data] } : prev
              );
              break;
            case 'error':
              setLookup((prev) => (prev ? { ...prev, error: event.data } : prev));
              break;
          }
        }
      } catch (err) {
        if (err instanceof Error && err.name === 'AbortError') return;
        const msg = err instanceof Error ? err.message : 'An error occurred';
        log.error('Lookup failed:', err);
        setLookup((prev) => (prev ? { ...prev, error: msg } : prev));
      } finally {
        if (controllerRef.current === controller) {
          controllerRef.current = null;
        }
        setLookup((prev) => (prev ? { ...prev, isStreaming: false } : prev));
      }
    },
    [defaultDeck]
  );

  const handleTokenTap = useCallback(
    (tokenStart: number) => {
      const token = tokenized.tokens.find((t) => t.start === tokenStart);
      if (!token) return;
      const sentence = tokenized.sentences[token.sentenceIndex];
      // Apply length cap around the tapped word so a giant unpunctuated
      // passage doesn't blow up prompt cost.
      const sentenceText = sentence ? capSentenceAroundToken(passage, sentence, token) : token.text;
      void lookupWord(token.start, token.text, sentenceText);
    },
    [tokenized, passage, lookupWord]
  );

  const handleRetryWithContext = useCallback(
    (_assistantMsgId: string, context: string) => {
      if (!lookup) return;
      const token = tokenized.tokens.find((t) => t.start === lookup.tokenStart);
      if (!token) return;
      const sentence = tokenized.sentences[token.sentenceIndex];
      const sentenceText = sentence ? capSentenceAroundToken(passage, sentence, token) : token.text;

      // Reuse the lookup path but pass userContext.
      controllerRef.current?.abort();
      const controller = new AbortController();
      controllerRef.current = controller;

      setLookup((prev) =>
        prev
          ? {
              ...prev,
              text: '',
              cardPreviews: [],
              error: null,
              isStreaming: true,
            }
          : prev
      );

      void (async () => {
        try {
          for await (const event of chatApi.stream(
            sentenceText,
            defaultDeck,
            [token.text],
            context,
            undefined,
            controller.signal
          )) {
            switch (event.type) {
              case 'text':
                setLookup((prev) => (prev ? { ...prev, text: event.data } : prev));
                break;
              case 'card_preview':
                setLookup((prev) =>
                  prev ? { ...prev, cardPreviews: [...prev.cardPreviews, event.data] } : prev
                );
                break;
              case 'error':
                setLookup((prev) => (prev ? { ...prev, error: event.data } : prev));
                break;
            }
          }
        } catch (err) {
          if (err instanceof Error && err.name === 'AbortError') return;
          const msg = err instanceof Error ? err.message : 'An error occurred';
          log.error('Retry failed:', err);
          setLookup((prev) => (prev ? { ...prev, error: msg } : prev));
        } finally {
          if (controllerRef.current === controller) {
            controllerRef.current = null;
          }
          setLookup((prev) => (prev ? { ...prev, isStreaming: false } : prev));
        }
      })();
    },
    [lookup, tokenized, passage, defaultDeck]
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

  return (
    <div className="flex-1 flex flex-col overflow-hidden relative">
      {/*
        Reading layout:
        - Mobile: text scrolls full-width; definition panel is a fixed-height
          bottom sheet always mounted (no layout shift on tap).
        - Desktop (md+): text on the left, panel as a right sidebar.
        We reserve space at the bottom (mobile) / right (desktop) so the
        panel never covers content.
      */}
      <div
        className={cn(
          'flex-1 overflow-y-auto px-3 py-4 sm:px-6 sm:py-6',
          // Reserve space for the bottom sheet (mobile) / right sidebar (desktop).
          'pb-[42vh] md:pb-6 md:pr-[360px]'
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
        leftHanded={leftHanded}
        onClose={() => {
          controllerRef.current?.abort();
          controllerRef.current = null;
          setLookup(null);
        }}
        onRetryWithContext={handleRetryWithContext}
      />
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
  // Recompute the added-word set when session cards change.
  const addedWords = useMemo(
    () => sessionCards.getWordsByLemma(),
    [sessionCards.cards, sessionCards.pendingQueue] // eslint-disable-line react-hooks/exhaustive-deps
  );

  // Walk the original passage, emit a <button> for each word-like token and
  // raw substring for the gaps between tokens — preserving original
  // whitespace, punctuation and newlines.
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
      <button
        key={`tok-${tok.start}`}
        type="button"
        onClick={() => onTokenTap(tok.start)}
        className={cn(
          'inline rounded px-0.5 -mx-0.5 transition-colors',
          'hover:bg-yellow-100 dark:hover:bg-yellow-500/20 focus:outline-none focus-visible:ring-2 focus-visible:ring-ring',
          isActive && 'bg-yellow-200 dark:bg-yellow-500/30',
          isAdded &&
            !isActive &&
            'underline decoration-dotted decoration-muted-foreground/60 underline-offset-4'
        )}
      >
        {tok.text}
      </button>
    );
    cursor = tok.end;
  }
  if (cursor < passage.length) {
    nodes.push(<span key={`gap-${cursor}`}>{passage.slice(cursor)}</span>);
  }

  return (
    <div
      className="whitespace-pre-wrap break-words text-lg leading-relaxed text-foreground"
      // The font-language-overrides hint helps the browser pick the right
      // script-specific font for Bangla/CJK etc.
      lang={undefined}
    >
      {nodes}
    </div>
  );
}

interface DefinitionPanelProps {
  lookup: LookupState | null;
  leftHanded: boolean;
  onClose: () => void;
  onRetryWithContext: (assistantMsgId: string, context: string) => void;
}

function DefinitionPanel({
  lookup,
  leftHanded,
  onClose,
  onRetryWithContext,
}: DefinitionPanelProps) {
  // Panel is ALWAYS mounted — empty state when nothing is selected, so a
  // tap never causes layout shift. Mobile: bottom sheet. Desktop: right
  // sidebar. Single component, responsive classes.
  return (
    <aside
      className={cn(
        'fixed inset-x-0 bottom-0 h-[40vh] bg-card border-t border-border z-30',
        'md:left-auto md:right-0 md:top-12 sm:md:top-14 md:bottom-0 md:h-auto md:w-[360px]',
        'md:border-l md:border-t-0',
        'flex flex-col'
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

      <div className="flex-1 overflow-y-auto px-3 py-3 space-y-3">
        {!lookup ? (
          <p className="text-sm text-muted-foreground italic">
            Tap a word in the passage to see its definition here.
          </p>
        ) : (
          <>
            {lookup.text && lookup.cardPreviews.length === 0 && (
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
    </aside>
  );
}
