import { useCallback, useEffect, useRef, useState } from 'react';
import type { CardPreview as CardPreviewType } from 'shared';
import { assertNever } from 'shared';
import { chatApi } from '@/lib/api/chat';
import { createLogger } from '@/lib/logger';
import { capSentenceAroundToken } from '@/lib/tokenize';
import type { TokenizeResult } from '@/lib/tokenize';

const log = createLogger('Reader');

export interface LookupState {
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

interface Options {
  tokenized: TokenizeResult;
  passage: string;
  language: string;
  defaultDeck: string;
}

/**
 * Tap-to-define. Each lookup is one user tap (never an effect), aborts the previous one, and
 * is aborted on close / edit / unmount. The only effects here clear state and abort.
 */
export function useReaderLookup({ tokenized, passage, language, defaultDeck }: Options) {
  const [lookup, setLookup] = useState<LookupState | null>(null);
  const [history, setHistory] = useState<number[]>([]);
  const cacheRef = useRef<Map<number, LookupState>>(new Map());
  const controllerRef = useRef<AbortController | null>(null);

  // Lookup cache is keyed by absolute char offset, which becomes meaningless
  // when the passage text changes (same offset = different word). Clear on
  // any passage/language change so a re-tap can't return a stale result.
  useEffect(() => {
    cacheRef.current.clear();
    setHistory([]);
    setLookup(null);
  }, [passage, language]);

  useEffect(() => {
    return () => {
      controllerRef.current?.abort();
    };
  }, []);

  const close = () => {
    controllerRef.current?.abort();
    controllerRef.current = null;
    setLookup(null);
  };

  /** Abort any lookup and forget all results (used when leaving reading mode). */
  const reset = () => {
    controllerRef.current?.abort();
    controllerRef.current = null;
    setLookup(null);
    cacheRef.current.clear();
    setHistory([]);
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
            case 'circuit_open':
            case 'not_found': {
              // not_found: no card was made; show the model's message in the panel.
              const message = event.type === 'error' ? event.data : event.data.message;
              setLookup((prev) => {
                if (!prev || prev.tokenStart !== tokenStart) return prev;
                final = { ...prev, error: message };
                return final;
              });
              break;
            }
            case 'usage':
            case 'done':
              break;
            default:
              assertNever(event);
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

  const handleRetryWithContext = useCallback(
    (_assistantMsgId: string, context: string) => {
      if (!lookup) return;
      const token = tokenized.tokens.find((t) => t.start === lookup.tokenStart);
      if (!token) return;
      const sentence = tokenized.sentences[token.sentenceIndex];
      const sentenceText = sentence ? capSentenceAroundToken(passage, sentence, token) : token.text;
      cacheRef.current.delete(token.start);
      void runLookup(token.start, token.text, sentenceText, context);
    },
    [lookup, tokenized, passage, runLookup]
  );

  const tokenWordFor = useCallback(
    (tokenStart: number): string => {
      const tok = tokenized.tokens.find((t) => t.start === tokenStart);
      if (tok) return tok.text;
      return cacheRef.current.get(tokenStart)?.word ?? '?';
    },
    [tokenized]
  );

  return {
    lookup,
    history,
    handleTokenTap,
    handleRetryWithContext,
    tokenWordFor,
    close,
    reset,
  };
}
