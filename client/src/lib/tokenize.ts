/**
 * Tokenization for Reader mode.
 *
 * Preferred path is Intl.Segmenter — it handles every script correctly
 * including ones without whitespace (CJK, Thai, Lao, Burmese, Khmer) and
 * understands word-internal punctuation (don't, well-known) better than
 * a regex.
 *
 * Firefox's bundled ICU4X currently ships incomplete dictionary data for
 * several Brahmic/Indic scripts (Bengali, Devanagari, Tamil, …), so
 * Intl.Segmenter('bn-IN', { granularity: 'word' }) silently drops some
 * valid words (e.g. তথা). Chrome/V8 and Node ship full data and segment
 * Bangla correctly.
 *
 * Strategy: probe Intl.Segmenter once at module load against a known
 * Bangla string. If it underproduces, mark Indic-script segmentation as
 * broken in this runtime and fall back to a Unicode-property regex for
 * passages that contain Indic characters. Everywhere else, prefer
 * Intl.Segmenter.
 *
 * The regex fallback uses \p{L}\p{M}\p{N} — letters, combining marks,
 * digits — which correctly preserves Bangla conjuncts (hasanta is \p{M}),
 * nukta letters, and vowel signs. It does not split on apostrophes or
 * hyphens, so it would mis-tokenize "don't" or "well-known"; not a
 * concern for the Indic-script case where the regex actually runs.
 */

export interface SentenceRange {
  /** Text content of the sentence (Segmenter includes its trailing space). */
  text: string;
  /** Inclusive start char index into the original passage. */
  start: number;
  /** Exclusive end char index into the original passage. */
  end: number;
  /** Word-like tokens within this sentence, pre-grouped so consumers
   *  don't need to filter the flat `tokens` list per sentence. */
  tokens: ReaderToken[];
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

// UAX #29-aware word regex (subset).
//
//   - WB5: ALetter × ALetter — runs of letters/marks/digits stay together
//     (handled by [\p{L}\p{M}\p{N}]).
//   - WB6/7: ALetter (MidLetter|Single_Quote) ALetter — keep contractions
//     and Romance-language elisions together: "don't", "l'avenir", "we're",
//     "I'll". Covers ' (U+0027) and ’ (U+2019, "right single quotation mark"
//     which iOS/macOS auto-insert).
//   - WB11/12: Numeric (MidNum|MidNumLet) Numeric — keep numeric formatting
//     together: "1,000", "3.14".
//   - Hyphens between letters: UAX #29 default DOES break ("well-known"
//     → "well" + "known"). We follow the spec here, not common intuition.
//
// Bangla / Spanish / Kurmanji are unaffected — those scripts don't use
// internal apostrophes or numeric separators inside vocabulary words.
const WORD_RE = /[\p{L}\p{M}\p{N}](?:[\p{L}\p{M}\p{N}]|['’](?=[\p{L}\p{M}])|[.,](?=\p{N}))*/gu;

// Any character in the Brahmic/Indic block range. Used to decide whether
// the runtime's potentially-broken Indic word-segmentation matters for
// this passage. Devanagari (0900–097F), Bengali (0980–09FF), Gurmukhi
// (0A00–0A7F), Gujarati (0A80–0AFF), Oriya (0B00–0B7F), Tamil (0B80–0BFF),
// Telugu (0C00–0C7F), Kannada (0C80–0CFF), Malayalam (0D00–0D7F).
const INDIC_RE = /[ऀ-ൿ]/;

// Scripts where words are NOT whitespace-separated. The regex fallback
// would collapse a whole run into a single token here (e.g. "中国学生"
// becomes one token instead of "中国" + "学生"). For these scripts we
// MUST use Intl.Segmenter even if its output is imperfect — anything is
// better than a 100-character single token. Covers:
//   CJK Unified Ideographs (Han), Hiragana, Katakana, Hangul,
//   CJK symbols & punctuation, Thai, Lao, Khmer, Myanmar.
const NON_WHITESPACE_SCRIPT_RE = new RegExp(
  '[' +
    '　-〿' + // CJK symbols & punctuation (incl. ideographic space)
    '぀-ヿ' + // Hiragana + Katakana
    '㐀-䶿' + // CJK ext-A
    '一-鿿' + // CJK unified ideographs
    '가-힯' + // Hangul
    '฀-๿' + // Thai
    '຀-໿' + // Lao
    'ក-៿' + // Khmer
    'က-႟' + // Myanmar
    ']'
);

let _indicSegmenterWorksCache: boolean | null = null;

/**
 * One-time probe: does this runtime's Intl.Segmenter actually segment
 * Bangla into words? If the dictionary data is missing it will return
 * fewer than 3 word-like segments for a three-word string. Result is
 * cached for the process lifetime.
 *
 * Exported for tests.
 */
export function indicSegmenterWorks(): boolean {
  if (_indicSegmenterWorksCache !== null) return _indicSegmenterWorksCache;
  if (typeof Intl === 'undefined' || typeof Intl.Segmenter !== 'function') {
    _indicSegmenterWorksCache = false;
    return false;
  }
  try {
    const seg = new Intl.Segmenter('bn-IN', { granularity: 'word' });
    // Three obvious Bangla words separated by ASCII spaces. Firefox drops
    // the middle one (তথা); Chrome/Node return all three.
    const probe = 'ক তথা খ';
    let wordCount = 0;
    for (const s of seg.segment(probe)) {
      if (s.isWordLike) wordCount++;
    }
    _indicSegmenterWorksCache = wordCount === 3;
    return _indicSegmenterWorksCache;
  } catch {
    _indicSegmenterWorksCache = false;
    return false;
  }
}

/** Test hook: reset the probe cache. */
export function _resetIndicProbeForTests(): void {
  _indicSegmenterWorksCache = null;
}

interface WordHit {
  text: string;
  index: number;
}

function wordsByRegex(sentenceText: string): WordHit[] {
  const out: WordHit[] = [];
  for (const m of sentenceText.matchAll(WORD_RE)) {
    out.push({ text: m[0], index: m.index ?? 0 });
  }
  return out;
}

function wordsBySegmenter(sentenceText: string, locale: string): WordHit[] {
  const seg = new Intl.Segmenter(locale, { granularity: 'word' });
  const out: WordHit[] = [];
  for (const s of seg.segment(sentenceText)) {
    if (s.isWordLike) out.push({ text: s.segment, index: s.index });
  }
  return out;
}

/**
 * Tokenize a passage into sentences and word-like tokens.
 *
 * @param passage  The raw text.
 * @param language  BCP-47 tag (e.g. bn-IN, es-MX). Falls back to
 *                  navigator.language if undefined. Used for sentence
 *                  segmentation always, and for word segmentation when
 *                  Intl.Segmenter is the active path.
 */
export function tokenizePassage(passage: string, language?: string): TokenizeResult {
  if (!passage) return { sentences: [], tokens: [] };
  const locale = language || globalThis.navigator?.language || 'en';

  // Sentence segmentation always via Intl.Segmenter — sentence rules
  // (whitespace + sentence-terminator punctuation like দাঁড়ি) are not
  // dictionary-based and work reliably across implementations.
  const sentences: SentenceRange[] = [];
  if (typeof Intl !== 'undefined' && typeof Intl.Segmenter === 'function') {
    const sentenceSegmenter = new Intl.Segmenter(locale, { granularity: 'sentence' });
    for (const seg of sentenceSegmenter.segment(passage)) {
      if (!seg.segment) continue;
      sentences.push({
        text: seg.segment,
        start: seg.index,
        end: seg.index + seg.segment.length,
        tokens: [],
      });
    }
  }
  if (sentences.length === 0) {
    sentences.push({ text: passage, start: 0, end: passage.length, tokens: [] });
  }

  // Pick word-segmentation strategy once for the whole passage.
  //
  //   1. Intl.Segmenter unavailable  → regex (only option)
  //   2. Passage has CJK/Thai/etc.   → Intl.Segmenter (regex would collapse
  //      whole runs without whitespace into a single useless token)
  //   3. Passage has Indic & probe failed → regex (recovers dropped words
  //      like তথা on Firefox)
  //   4. Otherwise                   → Intl.Segmenter (the better path)
  const segmenterAvailable = typeof Intl !== 'undefined' && typeof Intl.Segmenter === 'function';
  const hasNonWhitespaceScript = NON_WHITESPACE_SCRIPT_RE.test(passage);
  const hasIndic = INDIC_RE.test(passage);
  const useRegex =
    !segmenterAvailable || (!hasNonWhitespaceScript && hasIndic && !indicSegmenterWorks());

  const tokens: ReaderToken[] = [];
  for (let i = 0; i < sentences.length; i++) {
    const sentence = sentences[i];
    if (!sentence) continue;
    const hits = useRegex ? wordsByRegex(sentence.text) : wordsBySegmenter(sentence.text, locale);
    for (const hit of hits) {
      const absStart = sentence.start + hit.index;
      const token: ReaderToken = {
        text: hit.text,
        start: absStart,
        end: absStart + hit.text.length,
        sentenceIndex: i,
        isWordLike: true,
      };
      tokens.push(token);
      sentence.tokens.push(token);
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

/** The sentences sent for translation: trimmed, blank ones (e.g. blank lines) skipped. */
export function translatableSentences(sentences: SentenceRange[]): string[] {
  return sentences.map((s) => s.text.trim()).filter(Boolean);
}

/**
 * Map translations of {@link translatableSentences} back onto every sentence by index, with
 * `''` for blank ones. Returns null when they were made for a different sentence list.
 */
export function alignTranslations(
  sentences: SentenceRange[],
  sentTexts: string[],
  translations: string[]
): string[] | null {
  const texts = translatableSentences(sentences);
  if (sentTexts.length !== texts.length || sentTexts.some((t, i) => t !== texts[i])) return null;
  let next = 0;
  return sentences.map((s) => (s.text.trim() ? (translations[next++] ?? '') : ''));
}
