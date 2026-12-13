import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { ComprehensibilityEvent, StoryNewWord } from 'shared';
import { assertNever } from 'shared';
import { ankiApi } from '@/lib/api/anki';
import { namesApi } from '@/lib/api/names';
import { useStreamingFetch } from '@/hooks/useStreamingFetch';
import { useRefreshCircuit } from '@/hooks/useCircuitStatus';
import { createLogger } from '@/lib/logger';
import { pendingIndexBuildCalls } from '@/lib/indexBuild';
import type { TokenizeResult } from '@/lib/tokenize';
import {
  useReaderStore,
  comprehensibilityAttemptKey,
  COMPREHENSIBILITY_FAILED_MESSAGE,
} from './readerStore';

const log = createLogger('Reader');

interface Options {
  passage: string;
  deck: string;
  isReading: boolean;
  tokenized: TokenizeResult;
  /** A story's glosses, sent so the reply's new words carry them (none for a pasted passage). */
  glosses?: StoryNewWord[];
}

export interface ComprehensibilityProgress {
  cacheKnown: number;
  needingAi: number;
  total: number;
  lemmaIndexDegraded: boolean;
}

/**
 * Checks which passage words are in the deck when "Highlight unknown" is on (may be a paid
 * call: new surfaces are lemmatized). A page is checked only after a tap: switching Highlight
 * unknown on checks the page shown, and each other page waits for "Highlight this page"
 * (`checkPage`), unless the user chose `autoCheckPages`, or the Text is a story (its check
 * comes with it). Brakes (all required): the per-mount `comprehensibilityAttemptRef`, the persisted
 * `failedAttempts` marker (mark on start, clear on done / toggle-off / Retry). The server-side
 * index build is never auto-confirmed. Effect deps are stable values only; `useStreamingFetch`
 * returns a memoized object, and only its stable `run` is a dependency.
 */
export function useComprehensibility({ passage, deck, isReading, tokenized, glosses }: Options) {
  const showComprehensibility = useReaderStore((s) => s.showComprehensibility);
  const setShowComprehensibility = useReaderStore((s) => s.setShowComprehensibility);
  const comprehensibilityCache = useReaderStore((s) => s.comprehensibilityCache);
  const setComprehensibilityCache = useReaderStore((s) => s.setComprehensibilityCache);
  const failedAttempts = useReaderStore((s) => s.failedAttempts);
  const markAttemptStarted = useReaderStore((s) => s.markAttemptStarted);
  const clearAttempt = useReaderStore((s) => s.clearAttempt);
  const autoCheckPages = useReaderStore((s) => s.autoCheckPages);
  // The page (attempt key) the user tapped to check; the effect runs only for it unless
  // pages are checked automatically.
  const [requestedKey, setRequestedKey] = useState<string | null>(null);
  const isStory = glosses !== undefined;

  // Read at request time, not a dependency: a new story object must not re-create
  // `startCheck` (the auto-run effect depends on it; the attempt ref is the brake, not this).
  const glossesRef = useRef(glosses);
  glossesRef.current = glosses;

  const comprehensibilityStream = useStreamingFetch<ComprehensibilityEvent>();
  const { run: runComprehensibility } = comprehensibilityStream;
  const isChecking = comprehensibilityStream.isRunning;
  const refreshCircuit = useRefreshCircuit();
  // Guards the auto-check effect to exactly one attempt per (passage, deck).
  // Without this, an errored or aborted run leaves the result cache empty,
  // so the effect's success guard never engages and it retries forever.
  const comprehensibilityAttemptRef = useRef<string | null>(null);
  // AI calls of a deck index build the server skipped awaiting confirmation. Kept
  // after the stream settles; only the button acts on it.
  const [pendingIndexCalls, setPendingIndexCalls] = useState<number | null>(null);
  const [comprehensibilityError, setComprehensibilityError] = useState<string | null>(null);
  const [progress, setProgress] = useState<ComprehensibilityProgress | null>(null);

  const comprehensibility = useMemo(() => {
    if (!comprehensibilityCache) return null;
    if (comprehensibilityCache.passage !== passage) return null;
    if (comprehensibilityCache.deck !== deck) return null;
    return comprehensibilityCache;
  }, [comprehensibilityCache, passage, deck]);

  const unknownSurfaceSet = useMemo(() => {
    if (!comprehensibility) return null;
    return new Set(comprehensibility.unknownSurfaces.map((s) => s.toLowerCase()));
  }, [comprehensibility]);

  const nameSurfaceSet = useMemo(() => {
    if (!comprehensibility) return null;
    return new Set(comprehensibility.nameSurfaces.map((s) => s.toLowerCase()));
  }, [comprehensibility]);

  const setSurfaceIsName = useReaderStore((s) => s.setSurfaceIsName);
  // One user tap: the underline changes at once, the server list follows (free route), and a
  // failed save puts the underline back. Never starts an AI call.
  const markName = useCallback(
    (surface: string, isName: boolean) => {
      if (!deck) return;
      setSurfaceIsName(surface, isName);
      namesApi.set({ deck, surface, isName }).catch((err: unknown) => {
        log.error('Saving the name failed', err);
        setSurfaceIsName(surface, !isName);
      });
    },
    [deck, setSurfaceIsName]
  );

  // Runs one comprehensibility check. `confirmIndexBuild` is true only when the user tapped
  // the 'build deck index' button; `retryIndexBuild` only for the Retry click. The auto-run
  // effect sets neither.
  const startCheck = useCallback(
    (confirmIndexBuild: boolean, retryIndexBuild = false) => {
      if (!deck) return;
      // Dedupe surface forms (case-insensitive) and attach the sentence each
      // form first appeared in for AI disambiguation.
      const seen = new Map<string, { surface: string; sentence: string }>();
      for (const tok of tokenized.tokens) {
        const key = tok.text.toLowerCase();
        if (seen.has(key)) continue;
        const sentence = tokenized.sentences[tok.sentenceIndex]?.text.trim() ?? '';
        seen.set(key, { surface: tok.text, sentence });
      }
      const forms = Array.from(seen.values());
      if (forms.length === 0) return;

      setComprehensibilityError(null);
      setProgress(null);
      setPendingIndexCalls(null);
      runComprehensibility(
        (signal) =>
          ankiApi.comprehensibility(
            {
              forms,
              ...(glossesRef.current?.length ? { glosses: glossesRef.current } : {}),
              deck,
              ...(confirmIndexBuild ? { confirmIndexBuild: true } : {}),
              ...(retryIndexBuild ? { retryIndexBuild: true } : {}),
            },
            signal
          ),
        {
          onEvent: (event) => {
            switch (event.type) {
              case 'cache_check':
                setProgress(event.data);
                setPendingIndexCalls(pendingIndexBuildCalls(event.data.indexBuildCalls));
                break;
              case 'done':
                clearAttempt(comprehensibilityAttemptKey(deck, passage));
                setComprehensibilityCache({
                  passage,
                  deck,
                  total: event.data.total,
                  knownCount: event.data.knownCount,
                  unknownSurfaces: event.data.unknownSurfaces,
                  nameSurfaces: event.data.nameSurfaces,
                  newWords: event.data.newWords,
                });
                break;
              case 'circuit_open':
                // Cost breaker tripped. Surface the actionable message here and
                // refresh the global banner so it appears immediately.
                setComprehensibilityError(event.data.message);
                refreshCircuit();
                break;
              case 'error':
                setComprehensibilityError(event.data);
                break;
              default:
                assertNever(event);
            }
          },
          onError: (msg) => {
            log.error('Comprehensibility check failed', msg);
            setComprehensibilityError(msg);
          },
          onSettled: () => setProgress(null),
        }
      );
    },
    [
      tokenized.tokens,
      tokenized.sentences,
      passage,
      deck,
      setComprehensibilityCache,
      runComprehensibility,
      refreshCircuit,
      clearAttempt,
    ]
  );

  useEffect(() => {
    if (!showComprehensibility) {
      // Re-enabling after a disable is a fresh, user-initiated attempt.
      comprehensibilityAttemptRef.current = null;
      clearAttempt(comprehensibilityAttemptKey(deck, passage));
      return;
    }
    if (comprehensibility !== null) return;
    if (!isReading) return;
    if (tokenized.tokens.length === 0) return;
    if (!deck) {
      setComprehensibilityError(
        'No deck set for this language; choose one in Settings, Languages.'
      );
      return;
    }

    // One attempt per passage+deck. An error does NOT auto-retry — the user
    // re-triggers by toggling off/on. This is the brake the original loop
    // lacked; the circuit breaker is the server-side backstop.
    const attemptKey = comprehensibilityAttemptKey(deck, passage);
    if (!autoCheckPages && !isStory && requestedKey !== attemptKey) return;
    if (comprehensibilityAttemptRef.current === attemptKey) return;
    // Persisted marker: failed, or the page reloaded mid-request. Only Retry re-runs it.
    if (failedAttempts.includes(attemptKey)) return;
    comprehensibilityAttemptRef.current = attemptKey;
    markAttemptStarted(attemptKey);

    startCheck(false);
  }, [
    showComprehensibility,
    comprehensibility,
    isReading,
    tokenized.tokens,
    tokenized.sentences,
    passage,
    deck,
    startCheck,
    failedAttempts,
    markAttemptStarted,
    clearAttempt,
    autoCheckPages,
    isStory,
    requestedKey,
  ]);

  const notice =
    comprehensibilityError ??
    (showComprehensibility &&
    comprehensibility === null &&
    !isChecking &&
    failedAttempts.includes(comprehensibilityAttemptKey(deck, passage))
      ? COMPREHENSIBILITY_FAILED_MESSAGE
      : null);

  // Switching it on is the tap that checks the page shown.
  const toggle = () => {
    if (!showComprehensibility) setRequestedKey(comprehensibilityAttemptKey(deck, passage));
    setShowComprehensibility(!showComprehensibility);
    setComprehensibilityError(null);
  };

  const checkPage = () => setRequestedKey(comprehensibilityAttemptKey(deck, passage));

  /** On, no result for this page, and nothing started it: the page waits for a tap. */
  const awaitingTap =
    showComprehensibility &&
    isReading &&
    comprehensibility === null &&
    !isChecking &&
    !autoCheckPages &&
    !isStory &&
    requestedKey !== comprehensibilityAttemptKey(deck, passage) &&
    !failedAttempts.includes(comprehensibilityAttemptKey(deck, passage));

  // The Retry button is a user click, so it lifts the server's failure backoff for a small
  // index build (`retryIndexBuild`); it never confirms a large build. It starts the check
  // itself, with the same attempt ref and persisted marker as the auto-run, so the effect
  // does not fire a second request; the automatic path never passes the confirmation.
  const retry = () => {
    const attemptKey = comprehensibilityAttemptKey(deck, passage);
    setComprehensibilityError(null);
    setComprehensibilityCache(null);
    comprehensibilityAttemptRef.current = attemptKey;
    markAttemptStarted(attemptKey);
    startCheck(false, true);
  };

  return {
    enabled: showComprehensibility,
    result: comprehensibility,
    unknownSurfaceSet,
    nameSurfaceSet,
    markName,
    isChecking,
    progress,
    pendingIndexCalls,
    notice,
    startCheck,
    toggle,
    retry,
    checkPage,
    awaitingTap,
  };
}
