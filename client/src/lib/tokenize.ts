/**
 * Tokenization for Reader mode.
 *
 * Sentences: Intl.Segmenter (locale-aware, handles দাঁড়ি / Latin
 * punctuation / CJK uniformly).
 *
 * Words: Unicode-property regex \p{L}/\p{M}/\p{N}. We do NOT use
 * Intl.Segmenter for words because its Bangla word-segmentation differs
 * between ICU versions — Firefox's ICU drops some Bangla tokens (e.g.
 * তথা) that Node's ICU returns. The regex is deterministic across all
 * browsers and works correctly for Bangla conjuncts/nukta because
 * combining marks are explicitly in the character class.
 *
 * Returns sentence ranges and word-like tokens with absolute char offsets
 * into the original passage. Whitespace/punctuation is NOT emitted as
 * tokens; consumers should slice the original passage for the gaps between
 * tokens so original formatting is preserved.
 */

export interface SentenceRange {
  /** Text content of the sentence (Segmenter includes its trailing space). */
  text: string;
  /** Inclusive start char index into the original passage. */
  start: number;
  /** Exclusive end char index into the original passage. */
  end: number;
}

export interface ReaderToken {
  /** The word-like token text. */
  text: string;
  /** Inclusive start char index into the original passage. */
  start: number;
  /** Exclusive end char index into the original passage. */
  end: number;
  /** Index into the sentences array of the containing sentence. */
  sentenceIndex: number;
  /** Always true -- non-word segments are filtered. */
  isWordLike: true;
}

export interface TokenizeResult {
  sentences: SentenceRange[];
  tokens: ReaderToken[];
}

// Unicode-property word regex. \p{L}=letter, \p{M}=combining mark (vowel
// signs, hasanta), \p{N}=digit. Deterministic across runtimes — does not
// depend on the bundled ICU dictionary data the way Intl.Segmenter does.
const WORD_RE = /[\p{L}\p{M}\p{N}]+/gu;

/**
 * Tokenize a passage into sentences and word-like tokens.
 *
 * @param passage  The raw text.
 * @param language  BCP-47 tag (e.g. bn-IN, es-MX). Falls back to
 *                  navigator.language if undefined. Only used for sentence
 *                  segmentation (words use a Unicode regex, see file
 *                  header).
 */
export function tokenizePassage(passage: string, language?: string): TokenizeResult {
  if (!passage) return { sentences: [], tokens: [] };
  const locale = language || globalThis.navigator?.language || 'en';

  const sentences: SentenceRange[] = [];
  if (typeof Intl !== 'undefined' && typeof Intl.Segmenter === 'function') {
    const sentenceSegmenter = new Intl.Segmenter(locale, { granularity: 'sentence' });
    for (const seg of sentenceSegmenter.segment(passage)) {
      if (!seg.segment) continue;
      sentences.push({
        text: seg.segment,
        start: seg.index,
        end: seg.index + seg.segment.length,
      });
    }
  }
  if (sentences.length === 0) {
    sentences.push({ text: passage, start: 0, end: passage.length });
  }

  const tokens: ReaderToken[] = [];
  for (let i = 0; i < sentences.length; i++) {
    const sentence = sentences[i];
    if (!sentence) continue;
    WORD_RE.lastIndex = 0;
    let match: RegExpExecArray | null;
    while ((match = WORD_RE.exec(sentence.text)) !== null) {
      const absStart = sentence.start + match.index;
      tokens.push({
        text: match[0],
        start: absStart,
        end: absStart + match[0].length,
        sentenceIndex: i,
        isWordLike: true,
      });
    }
  }

  return { sentences, tokens };
}

/**
 * Cap an extracted sentence to ~500 chars around the tapped token to keep
 * prompt cost bounded for giant unpunctuated passages. Snaps cut points to
 * the nearest whitespace so we do not slice mid-word.
 *
 * Returns the original sentence text if already short enough.
 */
const SENTENCE_MAX_LEN = 500;
const CONTEXT_BEFORE = 200;
const CONTEXT_AFTER = 300;

export function capSentenceAroundToken(
  passage: string,
  sentence: SentenceRange,
  token: ReaderToken
): string {
  if (sentence.end - sentence.start <= SENTENCE_MAX_LEN) return sentence.text;

  const tokenStart = token.start;
  const tokenEnd = token.end;

  let start = Math.max(sentence.start, tokenStart - CONTEXT_BEFORE);
  let end = Math.min(sentence.end, tokenEnd + CONTEXT_AFTER);

  if (start > sentence.start) {
    const wsIdx = passage.indexOf(' ', start);
    if (wsIdx !== -1 && wsIdx < tokenStart) start = wsIdx + 1;
  }
  if (end < sentence.end) {
    const wsIdx = passage.lastIndexOf(' ', end);
    if (wsIdx !== -1 && wsIdx > tokenEnd) end = wsIdx;
  }

  return passage.slice(start, end);
}
