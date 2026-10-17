import { Fragment, memo, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import Markdown from 'react-markdown';
import {
  Loader2,
  X,
  BookOpen,
  AlertTriangle,
  Languages,
  Rows3,
  Columns2,
  EyeOff,
  Brain,
} from 'lucide-react';
import type { CardPreview as CardPreviewType, ComprehensibilityEvent } from 'shared';
import { MAX_TRANSLATE_BATCH_SENTENCES, assertNever } from 'shared';
import { ankiApi, chatApi, translateApi } from '@/lib/api';
import { useStreamingFetch } from '@/hooks/useStreamingFetch';
import { useRefreshCircuit } from '@/hooks/useCircuitStatus';
import { createLogger } from '@/lib/logger';
import { cn } from '@/lib/utils';
import { READER_STORAGE_KEY } from '@/lib/storage-keys';
import { useSettingsStore } from '@/hooks/useSettings';
import { useSessionCards } from '@/hooks/useSessionCards';
import { useLanguages } from '@/hooks/useAnki';
import {
  tokenizePassage,
  capSentenceAroundToken,
  translatableSentences,
  alignTranslations,
} from '@/lib/tokenize';
import type { TokenizeResult } from '@/lib/tokenize';
import { checkScriptMismatch } from '@/lib/detectScript';
import { pendingIndexBuildCalls } from '@/lib/indexBuild';
import { Button } from './ui/Button';
import { CardPreview } from './CardPreview';

const log = createLogger('Reader');

type TranslationMode = 'off' | 'inline' | 'parallel';
type ParallelSide = 'source' | 'translation';

interface TranslationCache {
  passage: string;
  language: string;
  sentenceTexts: string[];
  translations: string[];
}

interface ComprehensibilityCache {
  passage: string;
  deck: string;
  total: number;
  knownCount: number;
  unknownSurfaces: string[];
}

interface ReaderPersistedState {
  passage: string;
  isReading: boolean;
  translationMode: TranslationMode;
  translationCache: TranslationCache | null;
  showComprehensibility: boolean;
  comprehensibilityCache: ComprehensibilityCache | null;
  /**
   * Attempt keys of paid auto-runs that started and never produced a cached result
   * (failed, aborted, or the page reloaded mid-request). Persisted so a reload cannot
   * silently re-fire them: a marked key waits for an explicit Retry click.
   */
  failedAttempts: string[];
}

interface ReaderStore extends ReaderPersistedState {
  setPassage: (p: string) => void;
  setIsReading: (r: boolean) => void;
  setTranslationMode: (m: TranslationMode) => void;
  setTranslationCache: (c: TranslationCache | null) => void;
  setShowComprehensibility: (v: boolean) => void;
  setComprehensibilityCache: (c: ComprehensibilityCache | null) => void;
  markAttemptStarted: (key: string) => void;
  clearAttempt: (key: string) => void;
  reset: () => void;
}

const MAX_FAILED_ATTEMPTS = 8;

// Same keys the per-mount brakes use: result + passage + deck/language.
const translationAttemptKey = (language: string, passage: string) =>
  `translate\u0000${language}\u0000${passage}`;
const comprehensibilityAttemptKey = (deck: string, passage: string) =>
  `comprehensibility\u0000${deck}\u0000${passage}`;

const TRANSLATION_FAILED_MESSAGE =
  'Translation did not finish last time. It will not run again until you retry.';
const COMPREHENSIBILITY_FAILED_MESSAGE =
  'The comprehension check did not finish last time. It will not run again until you retry.';

const DEFAULT_TEST_PASSAGE =
  'চর্যাপদ বাংলা ভাষার প্রাচীনতম কাব্য তথা সাহিত্য নিদর্শন। নব্য ভারতীয় আর্যভাষারও প্রাচীনতম রচনা এটি। খ্রিস্টীয় দশম থেকে দ্বাদশ শতাব্দীর মধ্যবর্তী সময়ে রচিত এই গীতিপদাবলির রচয়িতারা ছিলেন সহজিয়া বৌদ্ধ সিদ্ধাচার্যগণ। চর্যার রচনার সঠিক সময়কাল নিয়ে ইতিহাস গবেষকদের মধ্যে মতবিরোধ আছে। বৌদ্ধ ধর্মের গূঢ় অর্থ সাংকেতিক রূপের আশ্রয়ে ব্যাখ্যার উদ্দেশ্যেই তাঁরা পদগুলি রচনা করেছিলেন। বাংলা সাধন সংগীতের শাখাটির সূত্রপাতও এই চর্যাপদ থেকেই হয়। এই বিবেচনায় এটি ধর্মগ্রন্থজাতীয় রচনা। একই সঙ্গে সমকালীন বাংলার সামাজিক ও প্রাকৃতিক চিত্রাবলি এই পদগুলিতে উজ্জ্বল। এর সাহিত্যগুণ আজও চিত্তাকর্ষক।';

const useReaderStore = create<ReaderStore>()(
  persist(
    (set) => ({
      passage: DEFAULT_TEST_PASSAGE,
      isReading: false,
      translationMode: 'off',
      translationCache: null,
      showComprehensibility: false,
      comprehensibilityCache: null,
      failedAttempts: [],
      setPassage: (passage) =>
        set({ passage, translationCache: null, comprehensibilityCache: null, failedAttempts: [] }),
      setIsReading: (isReading) => set({ isReading }),
      setTranslationMode: (translationMode) => set({ translationMode }),
      setTranslationCache: (translationCache) => set({ translationCache }),
      setShowComprehensibility: (showComprehensibility) => set({ showComprehensibility }),
      setComprehensibilityCache: (comprehensibilityCache) => set({ comprehensibilityCache }),
      markAttemptStarted: (key) =>
        set((s) => ({
          failedAttempts: [...s.failedAttempts.filter((k) => k !== key), key].slice(
            -MAX_FAILED_ATTEMPTS
          ),
        })),
      clearAttempt: (key) =>
        set((s) =>
          s.failedAttempts.includes(key)
            ? { failedAttempts: s.failedAttempts.filter((k) => k !== key) }
            : s
        ),
      reset: () =>
        set({
          passage: '',
          isReading: false,
          translationMode: 'off',
          translationCache: null,
          showComprehensibility: false,
          comprehensibilityCache: null,
          failedAttempts: [],
        }),
    }),
    {
      name: READER_STORAGE_KEY,
      partialize: (state): ReaderPersistedState => ({
        passage: state.passage,
        isReading: state.isReading,
        translationMode: state.translationMode,
        translationCache: state.translationCache,
        showComprehensibility: state.showComprehensibility,
        comprehensibilityCache: state.comprehensibilityCache,
        failedAttempts: state.failedAttempts,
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
  const translationMode = useReaderStore((s) => s.translationMode);
  const setTranslationMode = useReaderStore((s) => s.setTranslationMode);
  const translationCache = useReaderStore((s) => s.translationCache);
  const setTranslationCache = useReaderStore((s) => s.setTranslationCache);
  const showComprehensibility = useReaderStore((s) => s.showComprehensibility);
  const setShowComprehensibility = useReaderStore((s) => s.setShowComprehensibility);
  const comprehensibilityCache = useReaderStore((s) => s.comprehensibilityCache);
  const setComprehensibilityCache = useReaderStore((s) => s.setComprehensibilityCache);
  const failedAttempts = useReaderStore((s) => s.failedAttempts);
  const markAttemptStarted = useReaderStore((s) => s.markAttemptStarted);
  const clearAttempt = useReaderStore((s) => s.clearAttempt);

  const defaultDeck = useSettingsStore((s) => s.settings.defaultDeck);
  const resolveActiveLanguage = useSettingsStore((s) => s.resolveActiveLanguage);
  const leftHanded = useSettingsStore((s) => s.settings.leftHanded);
  const { data: languages } = useLanguages();

  const language = resolveActiveLanguage(defaultDeck);
  const activeLang = languages?.find((l) => l.code === language);
  const expectedScript = activeLang?.script;

  const [lookup, setLookup] = useState<LookupState | null>(null);
  const [isTranslating, setIsTranslating] = useState(false);
  const [translationError, setTranslationError] = useState<string | null>(null);
  const comprehensibilityStream = useStreamingFetch<ComprehensibilityEvent>();
  const { run: runComprehensibility } = comprehensibilityStream;
  const isCheckingComprehensibility = comprehensibilityStream.isRunning;
  const refreshCircuit = useRefreshCircuit();
  // Same one-attempt brake for the translation effect (see there).
  const translationAttemptRef = useRef<string | null>(null);
  // Guards the auto-check effect to exactly one attempt per (passage, deck).
  // Without this, an errored or aborted run leaves the result cache empty,
  // so the effect's success guard never engages and it retries forever.
  const comprehensibilityAttemptRef = useRef<string | null>(null);
  // AI calls of a deck index build the server skipped awaiting confirmation. Kept
  // after the stream settles; only the button below acts on it.
  const [pendingIndexCalls, setPendingIndexCalls] = useState<number | null>(null);
  const [comprehensibilityError, setComprehensibilityError] = useState<string | null>(null);
  const [comprehensibilityProgress, setComprehensibilityProgress] = useState<{
    cacheKnown: number;
    needingAi: number;
    total: number;
    lemmaIndexDegraded: boolean;
  } | null>(null);
  const cacheRef = useRef<Map<number, LookupState>>(new Map());
  const [history, setHistory] = useState<number[]>([]);
  const controllerRef = useRef<AbortController | null>(null);
  const translateControllerRef = useRef<AbortController | null>(null);

  const tokenized: TokenizeResult = useMemo(() => {
    if (!isReading || !passage) return { sentences: [], tokens: [] };
    return tokenizePassage(passage, language);
  }, [isReading, passage, language]);

  // Lookup cache is keyed by absolute char offset, which becomes meaningless
  // when the passage text changes (same offset = different word). Clear on
  // any passage/language change so a re-tap can't return a stale result.
  useEffect(() => {
    cacheRef.current.clear();
    setHistory([]);
    setLookup(null);
  }, [passage, language]);

  const mismatchWarning = useMemo(
    () =>
      passage.trim().length >= 5 ? checkScriptMismatch(passage, expectedScript, defaultDeck) : null,
    [passage, expectedScript, defaultDeck]
  );

  useEffect(() => {
    return () => {
      controllerRef.current?.abort();
      translateControllerRef.current?.abort();
    };
  }, []);

  const translations = useMemo<string[] | null>(() => {
    if (!translationCache) return null;
    if (translationCache.passage !== passage) return null;
    if (translationCache.language !== language) return null;
    return alignTranslations(
      tokenized.sentences,
      translationCache.sentenceTexts,
      translationCache.translations
    );
  }, [translationCache, passage, language, tokenized.sentences]);

  useEffect(() => {
    if (translationMode === 'off') {
      // Re-enabling after a disable is a fresh, user-initiated attempt.
      translationAttemptRef.current = null;
      clearAttempt(translationAttemptKey(language, passage));
      return;
    }
    if (translations !== null) return;
    if (!isReading) return;
    if (tokenized.sentences.length === 0) return;
    if (!language) {
      setTranslationError(
        'No language is configured for this deck. Set one in Settings before enabling translation.'
      );
      return;
    }

    const sentenceTexts = translatableSentences(tokenized.sentences);
    if (sentenceTexts.length === 0) return;
    if (sentenceTexts.length > MAX_TRANSLATE_BATCH_SENTENCES) {
      setTranslationError(
        `This passage has ${sentenceTexts.length} sentences; the translator caps at ${MAX_TRANSLATE_BATCH_SENTENCES}. Edit it shorter or split it up.`
      );
      return;
    }

    // One attempt per passage+language. A failed (or never-cached) run does NOT auto-retry;
    // the user re-triggers by toggling translation off/on. The start is deferred by a timer
    // so StrictMode's synchronous mount -> unmount -> mount sends one request.
    // A key left in the store (failed, or the page reloaded mid-request) waits for a Retry click.
    const attemptKey = translationAttemptKey(language, passage);
    if (translationAttemptRef.current === attemptKey) return;
    if (failedAttempts.includes(attemptKey)) return;
    const timer = setTimeout(() => {
      translationAttemptRef.current = attemptKey;
      markAttemptStarted(attemptKey);
      translateControllerRef.current?.abort();
      const controller = new AbortController();
      translateControllerRef.current = controller;
      setIsTranslating(true);
      setTranslationError(null);
      translateApi
        .passage({ sentences: sentenceTexts, passage, language }, controller.signal)
        .then((result) => {
          if (controller.signal.aborted) return;
          setTranslationCache({
            passage,
            language,
            sentenceTexts,
            translations: result.translations,
          });
          clearAttempt(attemptKey);
        })
        .catch((err) => {
          if (controller.signal.aborted) return;
          if (err instanceof Error && err.name === 'AbortError') return;
          log.error('Translate failed', err);
          setTranslationError(err instanceof Error ? err.message : 'Translation failed');
        })
        .finally(() => {
          if (translateControllerRef.current === controller) {
            translateControllerRef.current = null;
          }
          if (!controller.signal.aborted) setIsTranslating(false);
        });
    }, 0);
    return () => clearTimeout(timer);
  }, [
    translationMode,
    translations,
    isReading,
    tokenized.sentences,
    passage,
    language,
    setTranslationCache,
    failedAttempts,
    markAttemptStarted,
    clearAttempt,
  ]);

  const comprehensibility = useMemo(() => {
    if (!comprehensibilityCache) return null;
    if (comprehensibilityCache.passage !== passage) return null;
    if (comprehensibilityCache.deck !== defaultDeck) return null;
    return comprehensibilityCache;
  }, [comprehensibilityCache, passage, defaultDeck]);

  const unknownSurfaceSet = useMemo(() => {
    if (!comprehensibility) return null;
    return new Set(comprehensibility.unknownSurfaces.map((s) => s.toLowerCase()));
  }, [comprehensibility]);

  // Runs one comprehensibility check. `confirmIndexBuild` is true only when the
  // user tapped the 'build deck index' button; the auto-run effect never sets it.
  const startCheck = useCallback(
    (confirmIndexBuild: boolean) => {
      if (!defaultDeck) return;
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
      setComprehensibilityProgress(null);
      setPendingIndexCalls(null);
      runComprehensibility(
        (signal) =>
          ankiApi.comprehensibility(
            { forms, deck: defaultDeck, ...(confirmIndexBuild ? { confirmIndexBuild: true } : {}) },
            signal
          ),
        {
          onEvent: (event) => {
            switch (event.type) {
              case 'cache_check':
                setComprehensibilityProgress(event.data);
                setPendingIndexCalls(pendingIndexBuildCalls(event.data.indexBuildCalls));
                break;
              case 'done':
                clearAttempt(comprehensibilityAttemptKey(defaultDeck, passage));
                setComprehensibilityCache({
                  passage,
                  deck: defaultDeck,
                  total: event.data.total,
                  knownCount: event.data.knownCount,
                  unknownSurfaces: event.data.unknownSurfaces,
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
          onSettled: () => setComprehensibilityProgress(null),
        }
      );
    },
    [
      tokenized.tokens,
      tokenized.sentences,
      passage,
      defaultDeck,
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
      clearAttempt(comprehensibilityAttemptKey(defaultDeck, passage));
      return;
    }
    if (comprehensibility !== null) return;
    if (!isReading) return;
    if (tokenized.tokens.length === 0) return;
    if (!defaultDeck) {
      setComprehensibilityError('No deck selected; pick one before enabling this.');
      return;
    }

    // One attempt per passage+deck. An error does NOT auto-retry — the user
    // re-triggers by toggling off/on. This is the brake the original loop
    // lacked; the circuit breaker is the server-side backstop.
    const attemptKey = comprehensibilityAttemptKey(defaultDeck, passage);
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
    defaultDeck,
    startCheck,
    failedAttempts,
    markAttemptStarted,
    clearAttempt,
  ]);

  // A marker left by an earlier mount (failed or interrupted run) shows in the same error
  // box as a live error, with the same Retry button, so nothing shifts when it appears.
  const translationNotice =
    translationError ??
    (translationMode !== 'off' &&
    translations === null &&
    !isTranslating &&
    failedAttempts.includes(translationAttemptKey(language, passage))
      ? TRANSLATION_FAILED_MESSAGE
      : null);
  const comprehensibilityNotice =
    comprehensibilityError ??
    (showComprehensibility &&
    comprehensibility === null &&
    !isCheckingComprehensibility &&
    failedAttempts.includes(comprehensibilityAttemptKey(defaultDeck, passage))
      ? COMPREHENSIBILITY_FAILED_MESSAGE
      : null);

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

  const handleHistoryTap = useCallback(
    (tokenStart: number) => {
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
            {showComprehensibility && (
              // Reserved line: appears when the user switches the feature on, so
              // filling it later never moves the text below.
              <div className="flex min-h-7 items-center gap-2 text-xs text-muted-foreground">
                {pendingIndexCalls !== null && (
                  <>
                    <span>Deck index not built ({pendingIndexCalls} AI calls)</span>
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={isCheckingComprehensibility}
                      onClick={() => startCheck(true)}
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

  const isPanelExpanded = lookup !== null;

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
                isLoading={isTranslating}
                onChange={(m) => {
                  setTranslationMode(m);
                  setTranslationError(null);
                }}
              />
              <ComprehensibilityToggle
                enabled={showComprehensibility}
                isLoading={isCheckingComprehensibility}
                progress={comprehensibilityProgress}
                result={comprehensibility}
                onToggle={() => {
                  setShowComprehensibility(!showComprehensibility);
                  setComprehensibilityError(null);
                }}
              />
            </div>
            <Button variant="ghost" size="sm" onClick={onBack}>
              Back
            </Button>
          </div>
          {mismatchWarning && <MismatchBanner message={mismatchWarning.message} />}
          {translationNotice && (
            <div className="p-3 rounded-md bg-destructive/10 border border-destructive/20 text-sm">
              <p className="text-destructive">{translationNotice}</p>
              <Button
                variant="ghost"
                size="sm"
                className="mt-1"
                onClick={() => {
                  setTranslationError(null);
                  translationAttemptRef.current = null;
                  clearAttempt(translationAttemptKey(language, passage));
                  setTranslationCache(null);
                }}
              >
                Retry
              </Button>
            </div>
          )}
          {comprehensibilityNotice && (
            <div className="p-3 rounded-md bg-destructive/10 border border-destructive/20 text-sm">
              <p className="text-destructive">{comprehensibilityNotice}</p>
              <Button
                variant="ghost"
                size="sm"
                className="mt-1"
                onClick={() => {
                  setComprehensibilityError(null);
                  comprehensibilityAttemptRef.current = null;
                  clearAttempt(comprehensibilityAttemptKey(defaultDeck, passage));
                  setComprehensibilityCache(null);
                }}
              >
                Retry
              </Button>
            </div>
          )}
          <SentenceView
            passage={passage}
            tokenized={tokenized}
            activeTokenStart={lookup?.tokenStart ?? null}
            onTokenTap={handleTokenTap}
            translationMode={translationMode}
            translations={translations}
            isTranslating={isTranslating}
            unknownSurfaceSet={showComprehensibility ? unknownSurfaceSet : null}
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

interface TokenProps {
  text: string;
  tokenStart: number;
  isActive: boolean;
  isAdded: boolean;
  isUnknown: boolean;
  onTokenTap: (tokenStart: number) => void;
}

// Exclusive marker priority. A freshly-added word counts as known
// immediately, even if the comprehensibility check hasn't re-run, so it
// wins over the unknown marker.
function tokenMarkerClass(isActive: boolean, isAdded: boolean, isUnknown: boolean): string {
  if (isActive) return '';
  if (isAdded) return 'underline decoration-dotted decoration-green-600/70 underline-offset-4';
  if (isUnknown) return 'underline decoration-wavy decoration-red-500/60 underline-offset-4';
  return '';
}

const Token = memo(function Token({
  text,
  tokenStart,
  isActive,
  isAdded,
  isUnknown,
  onTokenTap,
}: TokenProps) {
  return (
    <span
      role="button"
      tabIndex={0}
      onClick={() => onTokenTap(tokenStart)}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          onTokenTap(tokenStart);
        }
      }}
      className={cn(
        'reader-token rounded px-0.5 transition-colors cursor-pointer',
        'hover:bg-yellow-100 dark:hover:bg-yellow-500/20',
        'focus:outline-none focus-visible:ring-2 focus-visible:ring-ring',
        isActive && 'bg-yellow-200 dark:bg-yellow-500/30',
        tokenMarkerClass(isActive, isAdded, isUnknown)
      )}
    >
      {text}
    </span>
  );
});

interface SentenceViewProps extends TokenizedViewProps {
  translationMode: TranslationMode;
  translations: string[] | null;
  isTranslating: boolean;
  unknownSurfaceSet: Set<string> | null;
}

function SentenceView({
  passage,
  tokenized,
  activeTokenStart,
  onTokenTap,
  translationMode,
  translations,
  isTranslating,
  unknownSurfaceSet,
}: SentenceViewProps) {
  const sessionCards = useSessionCards();
  const addedWords = useMemo(
    () => sessionCards.getWordsByLemma(),
    [sessionCards.cards, sessionCards.pendingQueue] // eslint-disable-line react-hooks/exhaustive-deps
  );

  if (tokenized.sentences.length === 0) return null;
  if (translationMode === 'parallel') {
    return (
      <ParallelView
        passage={passage}
        sentences={tokenized.sentences}
        activeTokenStart={activeTokenStart}
        addedWords={addedWords}
        onTokenTap={onTokenTap}
        translations={translations}
        isTranslating={isTranslating}
        unknownSurfaceSet={unknownSurfaceSet}
      />
    );
  }

  return (
    <div className="space-y-3">
      {tokenized.sentences.map((sentence, idx) => (
        <div key={sentence.start} className="space-y-1">
          <SentenceProse
            passage={passage}
            sentence={sentence}
            activeTokenStart={activeTokenStart}
            addedWords={addedWords}
            onTokenTap={onTokenTap}
            unknownSurfaceSet={unknownSurfaceSet}
          />
          {translationMode === 'inline' && (
            <TranslationCell
              text={translations?.[idx]}
              isTranslating={isTranslating}
              className="text-sm italic text-muted-foreground leading-relaxed pl-3 border-l-2 border-border"
            />
          )}
        </div>
      ))}
    </div>
  );
}

interface ParallelViewProps {
  passage: string;
  sentences: TokenizeResult['sentences'];
  activeTokenStart: number | null;
  addedWords: Set<string>;
  onTokenTap: (tokenStart: number) => void;
  translations: string[] | null;
  isTranslating: boolean;
  unknownSurfaceSet: Set<string> | null;
}

function ParallelView({
  passage,
  sentences,
  activeTokenStart,
  addedWords,
  onTokenTap,
  translations,
  isTranslating,
  unknownSurfaceSet,
}: ParallelViewProps) {
  const [mobileSide, setMobileSide] = useState<ParallelSide>('source');
  const showSource = mobileSide === 'source';
  const showTranslation = mobileSide === 'translation';

  return (
    <>
      <MobileParallelToggle side={mobileSide} onChange={setMobileSide} />
      <div className="md:grid md:grid-cols-2 md:gap-x-6 md:gap-y-3">
        {sentences.map((sentence, idx) => (
          <Fragment key={sentence.start}>
            <SentenceProse
              passage={passage}
              sentence={sentence}
              activeTokenStart={activeTokenStart}
              addedWords={addedWords}
              onTokenTap={onTokenTap}
              unknownSurfaceSet={unknownSurfaceSet}
              className={cn(!showSource && 'hidden md:block')}
            />
            <TranslationCell
              text={translations?.[idx]}
              isTranslating={isTranslating}
              className={cn(
                'text-base leading-relaxed text-muted-foreground',
                !showTranslation && 'hidden md:block'
              )}
            />
          </Fragment>
        ))}
      </div>
    </>
  );
}

interface SentenceProseProps {
  passage: string;
  sentence: TokenizeResult['sentences'][number];
  activeTokenStart: number | null;
  addedWords: Set<string>;
  onTokenTap: (tokenStart: number) => void;
  unknownSurfaceSet: Set<string> | null;
  className?: string;
}

function SentenceProse({
  passage,
  sentence,
  activeTokenStart,
  addedWords,
  onTokenTap,
  unknownSurfaceSet,
  className,
}: SentenceProseProps) {
  const nodes: ReactNode[] = [];
  let cursor = sentence.start;
  for (const tok of sentence.tokens) {
    if (tok.start > cursor) {
      nodes.push(<span key={`gap-${cursor}`}>{passage.slice(cursor, tok.start)}</span>);
    }
    nodes.push(
      <Token
        key={tok.start}
        text={tok.text}
        tokenStart={tok.start}
        isActive={activeTokenStart === tok.start}
        isAdded={addedWords.has(tok.text.toLowerCase().trim())}
        isUnknown={unknownSurfaceSet?.has(tok.text.toLowerCase()) ?? false}
        onTokenTap={onTokenTap}
      />
    );
    cursor = tok.end;
  }
  if (cursor < sentence.end) {
    nodes.push(<span key={`gap-${cursor}`}>{passage.slice(cursor, sentence.end)}</span>);
  }
  return (
    <div
      className={cn(
        'whitespace-pre-wrap break-words text-lg leading-relaxed text-foreground',
        className
      )}
    >
      {nodes}
    </div>
  );
}

interface TranslationCellProps {
  text: string | undefined;
  isTranslating: boolean;
  className?: string;
}

function TranslationCell({ text, isTranslating, className }: TranslationCellProps) {
  return (
    <div className={className}>
      {text ? (
        text
      ) : isTranslating ? (
        <span className="inline-flex items-center gap-2 text-muted-foreground/70">
          <Loader2 className="h-3 w-3 animate-spin" />
          <span className="text-xs">Translating…</span>
        </span>
      ) : (
        <span className="italic opacity-50">—</span>
      )}
    </div>
  );
}

interface ComprehensibilityToggleProps {
  enabled: boolean;
  isLoading: boolean;
  progress: {
    cacheKnown: number;
    needingAi: number;
    total: number;
    lemmaIndexDegraded: boolean;
  } | null;
  result: { total: number; knownCount: number } | null;
  onToggle: () => void;
}

function ComprehensibilityToggle({
  enabled,
  isLoading,
  progress,
  result,
  onToggle,
}: ComprehensibilityToggleProps) {
  const finalPct =
    result && result.total > 0 ? Math.round((result.knownCount / result.total) * 100) : null;
  const partialPct =
    progress && progress.total > 0
      ? Math.round((progress.cacheKnown / progress.total) * 100)
      : null;

  let trailing: ReactNode = null;
  let label = 'Show which words are not yet in your Anki deck';
  if (enabled) {
    if (finalPct !== null && result) {
      label = `Known: ${finalPct}% (${result.knownCount} of ${result.total} unique words)`;
      trailing = <span className="tabular-nums">{finalPct}%</span>;
    } else if (progress) {
      label = `${progress.cacheKnown}/${progress.total} from your deck, looking up ${progress.needingAi} more…`;
      trailing = (
        <span className="inline-flex items-center gap-1 tabular-nums">
          <span>{partialPct}%</span>
          <Loader2 className="h-3 w-3 animate-spin" />
        </span>
      );
    } else if (isLoading) {
      label = 'Checking…';
      trailing = <Loader2 className="h-3 w-3 animate-spin" />;
    }
  }
  return (
    <button
      type="button"
      onClick={onToggle}
      title={label}
      aria-label={label}
      aria-pressed={enabled}
      className={cn(
        'inline-flex items-center gap-1.5 rounded-md border px-2 py-1.5 text-xs transition-colors',
        enabled
          ? 'bg-primary/15 border-border text-foreground'
          : 'bg-background border-border text-muted-foreground hover:bg-muted'
      )}
    >
      <Brain className="h-3.5 w-3.5" />
      <span>Highlight unknown</span>
      {trailing}
    </button>
  );
}

interface TranslationModeToggleProps {
  mode: TranslationMode;
  isLoading: boolean;
  onChange: (m: TranslationMode) => void;
}

function TranslationModeToggle({ mode, isLoading, onChange }: TranslationModeToggleProps) {
  const opts: Array<{
    value: TranslationMode;
    icon: typeof EyeOff;
    short: string;
    long: string;
  }> = [
    { value: 'off', icon: EyeOff, short: 'Off', long: 'No English translation' },
    {
      value: 'inline',
      icon: Rows3,
      short: 'Below',
      long: 'English under each sentence',
    },
    {
      value: 'parallel',
      icon: Columns2,
      short: 'Side',
      long: 'English in a parallel column',
    },
  ];

  return (
    <div className="inline-flex items-center gap-2">
      <div className="inline-flex items-center gap-1 text-xs text-muted-foreground">
        <Languages className="h-3.5 w-3.5" />
        <span>English:</span>
        {isLoading && <Loader2 className="h-3 w-3 animate-spin" />}
      </div>
      <div
        className="inline-flex items-center rounded-md border border-border bg-background overflow-hidden"
        role="group"
        aria-label="Translation display mode"
      >
        {opts.map(({ value, icon: Icon, short, long }) => {
          const active = mode === value;
          return (
            <button
              key={value}
              type="button"
              onClick={() => onChange(value)}
              title={long}
              aria-label={long}
              aria-pressed={active}
              className={cn(
                'flex items-center gap-1 px-2 py-1.5 text-xs transition-colors',
                active ? 'bg-primary/15 text-foreground' : 'text-muted-foreground hover:bg-muted'
              )}
            >
              <Icon className="h-3.5 w-3.5" />
              <span>{short}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}

interface MobileParallelToggleProps {
  side: ParallelSide;
  onChange: (side: ParallelSide) => void;
}

function MobileParallelToggle({ side, onChange }: MobileParallelToggleProps) {
  return (
    <div
      className="md:hidden inline-flex rounded-md border border-border overflow-hidden text-xs"
      role="group"
      aria-label="Which column to show"
    >
      {(['source', 'translation'] as const).map((v) => (
        <button
          key={v}
          type="button"
          onClick={() => onChange(v)}
          aria-pressed={side === v}
          className={cn(
            'px-3 py-1 transition-colors',
            side === v ? 'bg-primary/15 text-foreground' : 'text-muted-foreground hover:bg-muted'
          )}
        >
          {v === 'source' ? 'Target' : 'English'}
        </button>
      ))}
    </div>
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
