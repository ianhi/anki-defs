import { useEffect, useMemo, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { MAX_TRANSLATE_BATCH_SENTENCES } from 'shared';
import type { TextPage } from 'shared';
import { translateApi } from '@/lib/api/chat';
import { textsApi } from '@/lib/api/texts';
import { createLogger } from '@/lib/logger';
import { errorMessage } from '@/lib/utils';
import { translatableSentences, alignTranslations } from '@/lib/tokenize';
import type { TokenizeResult } from '@/lib/tokenize';
import { textCache } from './openText';
import { useReaderStore } from './readerStore';

const log = createLogger('Reader');

interface Options {
  textId: string | null;
  /** The page shown (its saved English, if any, is `page.translation`). */
  page: TextPage | undefined;
  passage: string;
  language: string;
  isReading: boolean;
  sentences: TokenizeResult['sentences'];
}

/**
 * The English for the page shown, saved with the page on the server, so a page is translated
 * once ever. ONE paid call per page (`translateApi.passage`). Opening a Text never translates:
 * a tap does (picking a mode, or "Translate page"), and from then on each page shown in this
 * visit is translated as it appears ("armed", cleared when a Text opens). Brakes: one attempt
 * per page revision per mount, the start deferred (StrictMode sends one), no retry after an
 * error (its Retry is a tap), aborted when the page changes or the Reader unmounts.
 */
export function useReaderTranslation({
  textId,
  page,
  passage,
  language,
  isReading,
  sentences,
}: Options) {
  const queryClient = useQueryClient();
  const translationMode = useReaderStore((s) => s.translationMode);
  const setMode = useReaderStore((s) => s.setTranslationMode);
  const armTranslation = useReaderStore((s) => s.armTranslation);
  const armed = useReaderStore((s) => textId !== null && s.translateArmedFor === textId);

  const [isTranslating, setIsTranslating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const controllerRef = useRef<AbortController | null>(null);
  const attemptedRef = useRef(new Set<string>());

  const saved = page?.translation ?? null;
  const translations = useMemo<string[] | null>(
    () => (saved ? alignTranslations(sentences, saved.sentences, saved.translations) : null),
    [saved, sentences]
  );

  const sentenceTexts = useMemo(() => translatableSentences(sentences), [sentences]);
  // Why the page cannot be translated, before any call (null = it can).
  const blocked = !language
    ? 'No language is configured for this deck. Set one in Settings first.'
    : sentenceTexts.length > MAX_TRANSLATE_BATCH_SENTENCES
      ? `This page has ${sentenceTexts.length} sentences; the translator caps at ${MAX_TRANSLATE_BATCH_SENTENCES}.`
      : null;
  const pageKey = page ? `${page.id}:${page.revision}` : null;

  // A new page drops a running request and its error.
  useEffect(() => {
    setError(null);
    return () => {
      controllerRef.current?.abort();
      controllerRef.current = null;
      setIsTranslating(false);
    };
  }, [pageKey]);

  // The one place a request starts; read through a ref so the effect below needs no
  // unstable dependency.
  const runRef = useRef<() => void>(() => {});
  runRef.current = () => {
    if (!page || !textId || !pageKey || controllerRef.current) return;
    if (blocked || sentenceTexts.length === 0) return;
    attemptedRef.current.add(pageKey);
    const controller = new AbortController();
    controllerRef.current = controller;
    setIsTranslating(true);
    setError(null);
    translateApi
      .passage({ sentences: sentenceTexts, passage, language }, controller.signal)
      .then((result) => {
        if (controller.signal.aborted) return;
        const english = { sentences: sentenceTexts, translations: result.translations };
        textCache.page(queryClient, textId, { ...page, translation: english });
        // Keeping it is free; a failure only means a later visit translates again.
        textsApi
          .putPageTranslation(textId, page.id, { ...english, revision: page.revision })
          .then((p) => textCache.page(queryClient, textId, p))
          .catch((err: unknown) => log.error('Could not save the translation', err));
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

  // Armed: each page shown gets one attempt. Never on open (not armed yet), never twice.
  const wanted =
    armed && translationMode !== 'off' && isReading && translations === null && !blocked;
  useEffect(() => {
    if (!wanted || !pageKey || attemptedRef.current.has(pageKey)) return;
    const timer = setTimeout(() => runRef.current(), 0);
    return () => clearTimeout(timer);
  }, [wanted, pageKey]);

  /** A tap: translate this page now, and the pages shown after it. */
  const translate = () => {
    armTranslation();
    runRef.current();
  };

  return {
    translationMode,
    /** A tap on a mode: picking one translates the page shown and the pages after it. */
    setMode,
    translations,
    isTranslating,
    /** "Translate page" shows while a mode is on, the page has no English and nothing will
     *  translate it by itself (not armed, or its one attempt failed). */
    canTranslate:
      translationMode !== 'off' &&
      translations === null &&
      sentenceTexts.length > 0 &&
      !isTranslating &&
      error === null &&
      (!armed || (pageKey !== null && attemptedRef.current.has(pageKey))),
    /** Why "Translate page" cannot run here (no call is made). */
    blocked,
    /** The last request's error; its Retry is a `translate()` tap. */
    error,
    translate,
  };
}
