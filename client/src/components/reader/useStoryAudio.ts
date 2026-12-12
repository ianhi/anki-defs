import { useCallback, useEffect, useRef, useState } from 'react';
import { CONFIRM_ABOVE_CALLS } from 'shared';
import {
  hasServerTts,
  speakClip,
  stopPlayback,
  ttsPricePerChar,
  type SpeechSettings,
} from '@/lib/speech';
import { formatEstimate } from '@/lib/utils';

interface Options {
  paragraphs: string[];
  language: string;
  settings: SpeechSettings;
}

/**
 * "Play all": every paragraph in order, only after the Play all tap. With the server's (paid)
 * voice that is one `/api/tts/speak` per paragraph, and a `window.confirm` first when the story
 * has more than CONFIRM_ABOVE_CALLS paragraphs; `estimate` is the most it can cost (every clip
 * synthesized), or null when the voice is unpriced or free. Without one, the device voice
 * speaks them for free and nothing is asked.
 * The loop stops at the first error or breaker trip (no skipping, no retry), on Stop, and
 * on unmount. Cached clips cost nothing server-side. Nothing here runs from an effect
 * except the unmount cleanup that stops playback.
 */
export function useStoryAudio({ paragraphs, language, settings }: Options) {
  const paid = hasServerTts(settings, language);
  const pricePerChar = ttsPricePerChar(settings, language);
  const chars = paragraphs.reduce((n, p) => n + [...p].length, 0);
  const estimate = pricePerChar === null ? null : chars * pricePerChar;
  const [playingIndex, setPlayingIndex] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const busy = useRef(false);
  const stopped = useRef(false);

  useEffect(
    () => () => {
      stopped.current = true;
      stopPlayback();
    },
    []
  );

  const playAll = useCallback(async () => {
    if (busy.current || paragraphs.length === 0) return;
    if (
      paid &&
      paragraphs.length > CONFIRM_ABOVE_CALLS &&
      !window.confirm(
        `Playing all ${paragraphs.length} paragraphs may synthesize up to ${paragraphs.length} audio clips (${estimate === null ? 'paid' : `up to ${formatEstimate(estimate)}`}, cached after the first play). Continue?`
      )
    ) {
      return;
    }
    busy.current = true;
    stopped.current = false;
    setError(null);
    try {
      for (let i = 0; i < paragraphs.length; i++) {
        if (stopped.current) break;
        setPlayingIndex(i);
        const outcome = await speakClip(
          { text: paragraphs[i]!, language, seedText: paragraphs[0]!, settings },
          () => stopped.current
        );
        if (outcome === 'interrupted') break;
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      busy.current = false;
      setPlayingIndex(null);
    }
  }, [paragraphs, language, settings, paid, estimate]);

  const stop = useCallback(() => {
    stopped.current = true;
    stopPlayback();
  }, []);

  return { playAll, stop, playingIndex, isPlaying: playingIndex !== null, error, estimate };
}
