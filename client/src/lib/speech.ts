/**
 * One entry point for the "pronounce" buttons.
 *
 * With TTS enabled and a provider set for the card's language, plays the
 * server's real audio (`POST /api/tts/speak`, cached under the same filename
 * the card's media gets). Otherwise falls back to browser SpeechSynthesis.
 *
 * Cost safety: this only ever runs from a click handler. No retry here; a
 * failed server call falls back to browser speech for that click only, except a
 * tripped breaker (429), which the circuit banner reports and which does not
 * fall back (that would hide the trip).
 */
/* global Audio, HTMLAudioElement */

import type { Settings } from 'shared';
import { ttsApi } from './api/tts';
import { circuitNoticeFrom } from './api/core';
import { createLogger } from './logger';
import { speak as browserSpeak } from './tts';

const log = createLogger('Speech');

export type SpeechSettings = Pick<Settings, 'ttsEnabled' | '_ttsEffective'>;

/**
 * Whether the server will synthesize audio for `language`. Reads the server's own
 * resolution (`_ttsEffective`, from `select_provider_id`); the routing rule is not
 * re-implemented here. The base-code lookup only covers regional codes the server
 * did not list.
 */
export function hasServerTts(settings: SpeechSettings, language: string): boolean {
  if (!settings.ttsEnabled) return false;
  const effective = settings._ttsEffective ?? {};
  const entry = effective[language] ?? effective[language.split('-')[0]!];
  return Boolean(entry?.provider);
}

let current: { audio: HTMLAudioElement; url: string } | null = null;

function stopCurrent(): void {
  if (!current) return;
  current.audio.pause();
  URL.revokeObjectURL(current.url);
  current = null;
}

async function playBlob(blob: Blob): Promise<void> {
  stopCurrent();
  const url = URL.createObjectURL(blob);
  const audio = new Audio(url);
  const entry = { audio, url };
  current = entry;
  const release = () => {
    URL.revokeObjectURL(url);
    if (current === entry) current = null;
  };
  audio.addEventListener('ended', release, { once: true });
  audio.addEventListener('error', release, { once: true });
  try {
    await audio.play();
  } catch (err) {
    release();
    throw err;
  }
}

export interface SpeakRequest {
  text: string;
  /** Language code of the card's deck, e.g. `bn-IN`. */
  language: string;
  /** The note's first audio text (the word, or the cloze sentence): fixes the voice. */
  seedText: string;
  settings: SpeechSettings;
  /**
   * Settings voice preview: always the server, with exactly this voice, and never
   * browser speech (that would not be the voice being previewed). Failures throw.
   */
  voice?: string;
}

/** Speak `text`. Resolves when playback has started (or browser speech was queued). */
export async function speakText({ text, language, seedText, settings, voice }: SpeakRequest) {
  if (voice) {
    try {
      await playBlob(await ttsApi.speak({ text, language, seedText, voice }));
    } catch (err) {
      if (circuitNoticeFrom(err)) return;
      throw err;
    }
    return;
  }
  if (!hasServerTts(settings, language)) {
    browserSpeak(text, language);
    return;
  }
  try {
    await playBlob(await ttsApi.speak({ text, language, seedText }));
  } catch (err) {
    if (circuitNoticeFrom(err)) return; // the breaker banner already explains it
    log.warn('Server TTS failed, using browser speech for this click: %s', String(err));
    browserSpeak(text, language);
  }
}
