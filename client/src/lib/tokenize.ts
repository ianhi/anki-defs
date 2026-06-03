/**
 * Two-pass tokenization for Reader mode.
 *
 * Uses Intl.Segmenter which is locale-aware and handles Bangla conjuncts,
 * Spanish/Kurdish whitespace, CJK with no per-language regex.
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

/**
 * Tokenize a passage into sentences and word-like tokens.
 *
 * @param passage  The raw text.
 * @param language  BCP-47 tag (e.g. bn-IN, es-MX). Falls back to
 *                  navigator.language if undefined.
 */
export function tokenizePassage(passage: string, language?: string): TokenizeResult {
  const locale = language || globalThis.navigator?.language || 'en';

  if (typeof Intl === 'undefined' || typeof Intl.Segmenter !== 'function') {
    return fallbackTokenize(passage);
  }

  const sentenceSegmenter = new Intl.Segmenter(locale, { granularity: 'sentence' });
  const wordSegmenter = new Intl.Segmenter(locale, { granularity: 'word' });

  const sentences: SentenceRange[] = [];
  for (const seg of sentenceSegmenter.segment(passage)) {
    const text = seg.segment;
    if (!text) continue;
    sentences.push({
      text,
      start: seg.index,
      end: seg.index + text.length,
    });
  }

  if (sentences.length === 0 && passage.length > 0) {
    sentences.push({ text: passage, start: 0, end: passage.length });
  }

  const tokens: ReaderToken[] = [];
  for (let i = 0; i < sentences.length; i++) {
    const sentence = sentences[i];
    if (!sentence) continue;
    for (const seg of wordSegmenter.segment(sentence.text)) {
      if (!seg.isWordLike) continue;
      const absStart = sentence.start + seg.index;
      tokens.push({
        text: seg.segment,
        start: absStart,
        end: absStart + seg.segment.length,
        sentenceIndex: i,
        isWordLike: true,
      });
    }
  }

  return { sentences, tokens };
}

/** Minimal fallback for environments without Intl.Segmenter. */
function fallbackTokenize(passage: string): TokenizeResult {
  if (!passage) return { sentences: [], tokens: [] };
  const sentences: SentenceRange[] = [{ text: passage, start: 0, end: passage.length }];
  const tokens: ReaderToken[] = [];
  const re = /[\p{L}\p{N}\p{M}]+/gu;
  let m: RegExpExecArray | null;
  while ((m = re.exec(passage)) !== null) {
    tokens.push({
      text: m[0],
      start: m.index,
      end: m.index + m[0].length,
      sentenceIndex: 0,
      isWordLike: true,
    });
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
