/**
 * One entry point for the "pronounce" buttons.
 *
 * With TTS enabled and a provider set for the card's language, plays the
 * server's real audio (`POST /api/tts/speak`, cached under the same filename
 * the card's media gets). Otherwise the device's free voice speaks (`tts.ts`: the
 * browser's SpeechSynthesis, or the phone's in the Android app).
 *
 * Cost safety: this only ever runs from a click handler. No retry here; a
 * failed server call falls back to the device voice for that click only, except a
 * tripped breaker (429), which the circuit banner reports and which does not
 * fall back (that would hide the trip).
 */

import type { Settings } from 'shared';
import { ttsApi } from './api/tts';
import { circuitNoticeFrom } from './api/core';
import { createLogger } from './logger';
import { speak as deviceSpeak, stopSpeaking } from './tts';

const log = createLogger('Speech');

export type SpeechSettings = Pick<Settings, 'ttsEnabled' | '_ttsEffective'>;

/**
 * Whether the server will synthesize audio for `language`. Reads the server's own
 * resolution (`_ttsEffective`, from `select_provider_id`); the routing rule is not
 * re-implemented here. The base-code lookup only covers regional codes the server
 * did not list.
 */
export function hasServerTts(settings: SpeechSettings, language: string): boolean {
  return Boolean(effectiveTts(settings, language)?.provider);
}

/** USD per character the server's voice for `language` costs; null when it is unpriced or the
 *  browser voice speaks (free). */
export function ttsPricePerChar(settings: SpeechSettings, language: string): number | null {
  const entry = effectiveTts(settings, language);
  return entry?.provider ? entry.pricePerChar : null;
}

function effectiveTts(settings: SpeechSettings, language: string) {
  if (!settings.ttsEnabled) return undefined;
  const effective = settings._ttsEffective ?? {};
  return effective[language] ?? effective[language.split('-')[0]!];
}

let current: { audio: HTMLAudioElement; url: string } | null = null;

function stopCurrent(): void {
  if (!current) return;
  current.audio.pause();
  URL.revokeObjectURL(current.url);
  current = null;
}

/** Settles when `audio` ends ('ended'), is paused or replaced ('interrupted'), or fails (rejects). */
function finished(audio: HTMLAudioElement): Promise<'ended' | 'interrupted'> {
  const done = new Promise<'ended' | 'interrupted'>((resolve, reject) => {
    audio.addEventListener('ended', () => resolve('ended'), { once: true });
    // `pause` also fires just before `ended`; only a pause mid-clip is an interruption.
    audio.addEventListener('pause', () => audio.ended || resolve('interrupted'), { once: true });
    audio.addEventListener('error', () => reject(new Error('Audio playback failed')), {
      once: true,
    });
  });
  done.catch(() => {}); // the awaiting caller handles it; never an unhandled rejection
  return done;
}

/** Starts playback; `done` is wired before `play()` so a short clip cannot finish unseen. */
async function playBlob(blob: Blob) {
  stopCurrent();
  stopSpeaking();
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
  const done = finished(audio);
  try {
    await audio.play();
  } catch (err) {
    release();
    throw err;
  }
  return done;
}

/** The device voice, after stopping any server clip; settles when the speech does. */
function speakOnDevice(text: string, language: string): Promise<'ended' | 'interrupted'> {
  stopCurrent();
  return deviceSpeak(text, language);
}

/** Stop whatever is playing, server clip or device voice (a pending `speakClip` resolves 'interrupted'). */
export function stopPlayback(): void {
  stopCurrent();
  stopSpeaking();
}

/**
 * One clip of a sequence, resolving when it has finished playing: server audio when the
 * server has a voice for the language, else the device voice (free). Unlike `speakText`
 * there is no fallback: every failure, including a breaker trip (429), rejects so a
 * sequence can stop at the first one. `isCancelled` is checked once the (possibly slow)
 * synthesis returns, so Stop during a request does not play the clip.
 * Click-initiated only; never retried.
 */
export async function speakClip(
  { text, language, seedText, settings }: Omit<SpeakRequest, 'voice'>,
  isCancelled: () => boolean = () => false
): Promise<'ended' | 'interrupted'> {
  if (!hasServerTts(settings, language)) return speakOnDevice(text, language);
  const blob = await ttsApi.speak({ text, language, seedText });
  if (isCancelled()) return 'interrupted';
  return playBlob(blob);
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

/** Speak `text`. Settles when playback ends; rejects when neither voice could speak. */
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
    await speakOnDevice(text, language);
    return;
  }
  try {
    await playBlob(await ttsApi.speak({ text, language, seedText }));
  } catch (err) {
    if (circuitNoticeFrom(err)) return; // the breaker banner already explains it
    log.warn('Server TTS failed, using the device voice for this click: %s', String(err));
    await speakOnDevice(text, language);
  }
}
