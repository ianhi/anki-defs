import { CONFIRM_ABOVE_CALLS } from 'shared';
import type { CardType } from 'shared';
import { circuitNoticeFrom } from './api/core';
import { hasServerTts, type SpeechSettings } from './speech';

/** Audio clips the server synthesizes when it creates one note (embedded TTS). */
const CLIPS_PER_NOTE: Record<CardType, number> = { vocab: 2, cloze: 1, mcCloze: 2 };
/** AI completions a note makes besides audio: mcCloze asks for its distractors. */
const AI_CALLS_PER_NOTE: Record<CardType, number> = { vocab: 0, cloze: 0, mcCloze: 1 };

export interface BulkNote {
  cardType: CardType;
}

interface BulkEstimate {
  clips: number;
  aiCalls: number;
}

/** Paid work a bulk add will cause. Audio only counts when the language has server TTS. */
function estimateBulkAdd(
  notes: BulkNote[],
  settings: SpeechSettings,
  language: string
): BulkEstimate {
  let clips = 0;
  let aiCalls = 0;
  if (!hasServerTts(settings, language)) return { clips, aiCalls };
  for (const n of notes) {
    clips += CLIPS_PER_NOTE[n.cardType];
    aiCalls += AI_CALLS_PER_NOTE[n.cardType];
  }
  return { clips, aiCalls };
}

/**
 * Ask before a bulk add that would make more than CONFIRM_ABOVE_CALLS paid calls (audio
 * clips plus AI calls). Returns true to proceed (nothing to confirm, or the user agreed).
 */
export function confirmBulkAdd(
  notes: BulkNote[],
  settings: SpeechSettings,
  language: string
): boolean {
  const { clips, aiCalls } = estimateBulkAdd(notes, settings, language);
  if (clips + aiCalls <= CONFIRM_ABOVE_CALLS) return true;
  const extra = aiCalls > 0 ? ` and ${aiCalls} AI calls` : '';
  return window.confirm(
    `Adding ${notes.length} cards will generate about ${clips} audio clips${extra} (paid). Continue?`
  );
}

/** True when `err` is a cost-breaker trip: a bulk loop must stop, not continue or queue. */
export function isBreakerTrip(err: unknown): boolean {
  return circuitNoticeFrom(err) !== null;
}
