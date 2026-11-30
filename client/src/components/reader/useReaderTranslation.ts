import { useEffect, useMemo, useRef, useState } from 'react';
import { MAX_TRANSLATE_BATCH_SENTENCES } from 'shared';
import { translateApi } from '@/lib/api/chat';
import { createLogger } from '@/lib/logger';
import { errorMessage } from '@/lib/utils';
import { translatableSentences, alignTranslations } from '@/lib/tokenize';
import type { TokenizeResult } from '@/lib/tokenize';
import { useReaderStore } from './readerStore';
import type { TranslationMode } from './readerStore';

const log = createLogger('Reader');

interface Options {
  passage: string;
  language: string;
  sentences: TokenizeResult['sentences'];
}

/**
 * The English for the page shown. The mode (off / below / hold / parallel) only says how a
 * translation shows; it never starts one. `translate()` is the one paid call: ONE request for
 * the page, from a tap ("Translate page"), never on open, page turn or mode change, never
 * retried (an error shows with its own Retry tap). Leaving the page or unmounting aborts it.
 */
export function useReaderTranslation({ passage, language, sentences }: Options) {
  const translationMode = useReaderStore((s) => s.translationMode);
  const setMode = useReaderStore((s) => s.setTranslationMode);
  const translationCache = useReaderStore((s) => s.translationCache);
  const setTranslationCache = useReaderStore((s) => s.setTranslationCache);

  const [isTranslating, setIsTranslating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const controllerRef = useRef<AbortController | null>(null);

  // A new page (or text) drops a running request and its error.
  useEffect(() => {
    setError(null);
    return () => {
      controllerRef.current?.abort();
      controllerRef.current = null;
      setIsTranslating(false);
    };
  }, [passage, language]);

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

  const sentenceTexts = useMemo(() => translatableSentences(sentences), [sentences]);
  // Why the page cannot be translated, before any call (null = it can).
  const blocked = !language
    ? 'No language is configured for this deck. Set one in Settings first.'
    : sentenceTexts.length > MAX_TRANSLATE_BATCH_SENTENCES
      ? `This page has ${sentenceTexts.length} sentences; the translator caps at ${MAX_TRANSLATE_BATCH_SENTENCES}.`
      : null;

  const translate = () => {
    if (controllerRef.current || blocked || sentenceTexts.length === 0) return;
    const controller = new AbortController();
    controllerRef.current = controller;
    setIsTranslating(true);
    setError(null);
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
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        log.error('Translate failed', err);
        setError(errorMessage(err));
      })
      .finally(() => {
        if (controllerRef.current !== controller) return;
        controllerRef.current = null;
        setIsTranslating(false);
      });
  };

  /** "Translate page" shows while a mode is on and this page has no translation yet. */
  const canTranslate =
    translationMode !== 'off' && translations === null && sentenceTexts.length > 0;

  return {
    translationMode,
    setMode: (m: TranslationMode) => setMode(m),
    translations,
    isTranslating,
    canTranslate,
    /** Why "Translate page" cannot run here (no call is made). */
    blocked,
    /** The last request's error; its Retry is another `translate()` tap. */
    error,
    translate,
  };
}
