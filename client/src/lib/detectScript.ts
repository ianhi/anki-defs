/**
 * Simple Unicode-script detection for pasted passages.
 *
 * Used by Reader mode to warn when the pasted text doesn't match the
 * selected deck's language (a common silent failure — the AI returns
 * nonsense and the user can't tell why).
 *
 * Not a real language detector — we only check the dominant script. That's
 * enough to catch the common mistake (e.g. pasting English while a Bangla
 * deck is active). The expected script for a deck comes from the language
 * file's `script` field (shared/languages/*.json), not from a map here.
 */

export type Script = 'bengali' | 'tamil' | 'devanagari' | 'arabic' | 'latin' | 'unknown';

// Unicode block ranges per script. First match wins.
const RANGES: Array<[Script, number, number]> = [
  ['bengali', 0x0980, 0x09ff],
  ['tamil', 0x0b80, 0x0bff],
  ['devanagari', 0x0900, 0x097f],
  ['arabic', 0x0600, 0x06ff], // Arabic + Persian
  ['arabic', 0x0750, 0x077f], // Arabic Supplement (some Kurdish)
  ['latin', 0x0041, 0x005a], // A-Z
  ['latin', 0x0061, 0x007a], // a-z
  ['latin', 0x00c0, 0x024f], // Latin Extended-A/B (Spanish, Kurdish diacritics)
];

/**
 * Detect the dominant script in a passage. Returns `'unknown'` when there
 * are fewer than `minLetters` letters (default 5: too short to judge a pasted passage; a single
 * selected word passes 1).
 */
export function detectScript(text: string, minLetters = 5): Script {
  const counts: Partial<Record<Script, number>> = {};
  let total = 0;
  for (const ch of text) {
    const cp = ch.codePointAt(0);
    if (cp === undefined) continue;
    for (const [script, lo, hi] of RANGES) {
      if (cp >= lo && cp <= hi) {
        counts[script] = (counts[script] ?? 0) + 1;
        total++;
        break;
      }
    }
  }
  if (total < minLetters) return 'unknown';
  let best: Script = 'unknown';
  let bestCount = 0;
  for (const [s, c] of Object.entries(counts) as Array<[Script, number]>) {
    if (c > bestCount) {
      best = s;
      bestCount = c;
    }
  }
  return best;
}

/**
 * Returns a warning message if the detected script of `text` doesn't match
 * the `expectedScript` (which the caller should pull from the language
 * file's `script` field — `useLanguages()` exposes it). Returns null when
 * they match or we can't tell.
 */
export function checkScriptMismatch(
  text: string,
  expectedScript: string | undefined,
  deckName?: string
): { detected: Script; expected: string; message: string } | null {
  const detected = detectScript(text);
  if (detected === 'unknown' || !expectedScript) return null;
  if (detected === expectedScript.toLowerCase()) return null;
  const deckLabel = deckName ? `"${deckName}"` : 'your current deck';
  const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
  return {
    detected,
    expected: expectedScript,
    message: `This text looks like ${cap(detected)} script, but ${deckLabel} uses ${cap(expectedScript)}. Definitions may be wrong — switch decks or paste different text.`,
  };
}
