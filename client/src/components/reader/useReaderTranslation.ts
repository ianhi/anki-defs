import { useEffect, useMemo, useRef, useState } from 'react';
import { MAX_TRANSLATE_BATCH_SENTENCES } from 'shared';
import { translateApi } from '@/lib/api/chat';
import { createLogger } from '@/lib/logger';
import { translatableSentences, alignTranslations } from '@/lib/tokenize';
import type { TokenizeResult } from '@/lib/tokenize';
import { useReaderStore, translationAttemptKey, TRANSLATION_FAILED_MESSAGE } from './readerStore';
import type { TranslationMode } from './readerStore';

const log = createLogger('Reader');

interface Options {
  passage: string;
  language: string;
  isReading: boolean;
  sentences: TokenizeResult['sentences'];
}

/**
 * Paid auto-run: translates the passage when a translation mode is on.
 * Brakes (all required): the per-mount `translationAttemptRef`, the persisted
 * `failedAttempts` marker (mark on start, clear on success / toggle-off / Retry), and the
 * deferred setTimeout(0) start so StrictMode's mount/unmount/mount sends one request.
 * Effect deps are stable values only; the returned object is never an effect dependency.
 */
export function useReaderTranslation({ passage, language, isReading, sentences }: Options) {
  const translationMode = useReaderStore((s) => s.translationMode);
  const setStoreMode = useReaderStore((s) => s.setTranslationMode);
  const translationCache = useReaderStore((s) => s.translationCache);
  const setTranslationCache = useReaderStore((s) => s.setTranslationCache);
  const failedAttempts = useReaderStore((s) => s.failedAttempts);
  const markAttemptStarted = useReaderStore((s) => s.markAttemptStarted);
  const clearAttempt = useReaderStore((s) => s.clearAttempt);

  const [isTranslating, setIsTranslating] = useState(false);
  const [translationError, setTranslationError] = useState<string | null>(null);
  // One-attempt brake for the translation effect (see there).
  const translationAttemptRef = useRef<string | null>(null);
  const translateControllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => {
      translateControllerRef.current?.abort();
    };
  }, []);

  const translations = useMemo<string[] | null>(() => {
    if (!translationCache) return null;
    if (translationCache.passage !== passage) return null;
    if (translationCache.language !== language) return null;
    return alignTranslations(
      sentences,
      translationCache.sentenceTexts,
      translationCache.translations
    );
  }, [translationCache, passage, language, sentences]);

  useEffect(() => {
    if (translationMode === 'off') {
      // Re-enabling after a disable is a fresh, user-initiated attempt.
      translationAttemptRef.current = null;
      clearAttempt(translationAttemptKey(language, passage));
      return;
    }
    if (translations !== null) return;
    if (!isReading) return;
    if (sentences.length === 0) return;
    if (!language) {
      setTranslationError(
        'No language is configured for this deck. Set one in Settings before enabling translation.'
      );
      return;
    }

    const sentenceTexts = translatableSentences(sentences);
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
    sentences,
    passage,
    language,
    setTranslationCache,
    failedAttempts,
    markAttemptStarted,
    clearAttempt,
  ]);

  // A marker left by an earlier mount (failed or interrupted run) shows in the same error
  // box as a live error, with the same Retry button, so nothing shifts when it appears.
  const notice =
    translationError ??
    (translationMode !== 'off' &&
    translations === null &&
    !isTranslating &&
    failedAttempts.includes(translationAttemptKey(language, passage))
      ? TRANSLATION_FAILED_MESSAGE
      : null);

  const setMode = (m: TranslationMode) => {
    setStoreMode(m);
    setTranslationError(null);
  };

  const retry = () => {
    setTranslationError(null);
    translationAttemptRef.current = null;
    clearAttempt(translationAttemptKey(language, passage));
    setTranslationCache(null);
  };

  return { translationMode, setMode, translations, isTranslating, notice, retry };
}
