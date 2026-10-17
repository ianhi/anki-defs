import { describe, it, expect, afterEach, vi } from 'vitest';
import {
  tokenizePassage,
  capSentenceAroundToken,
  indicSegmenterWorks,
  translatableSentences,
  alignTranslations,
  _resetIndicProbeForTests,
} from './tokenize';

describe('tokenizePassage — Bangla', () => {
  it('splits a simple Bangla sentence into word-like tokens', () => {
    const { tokens } = tokenizePassage('আমি ভাত খাই।', 'bn-IN');
    expect(tokens.map((t) => t.text)).toEqual(['আমি', 'ভাত', 'খাই']);
    expect(tokens.every((t) => t.sentenceIndex === 0)).toBe(true);
  });

  it('keeps conjuncts (যুক্তাক্ষর) intact — does not split at hasanta', () => {
    const { tokens } = tokenizePassage('ক্ষমা অন্তর বিদ্যালয়ে যাচ্ছি।', 'bn-IN');
    expect(tokens.map((t) => t.text)).toEqual(['ক্ষমা', 'অন্তর', 'বিদ্যালয়ে', 'যাচ্ছি']);
  });

  it('keeps nukta letters intact (য়, ড়, ঢ়)', () => {
    const { tokens } = tokenizePassage('সে যায় বাড়ি।', 'bn-IN');
    expect(tokens.map((t) => t.text)).toEqual(['সে', 'যায়', 'বাড়ি']);
  });

  it('recognizes দাঁড়ি (।) as a sentence terminator', () => {
    const { sentences, tokens } = tokenizePassage('আমি বই পড়ি। তুমি কী করো?', 'bn-IN');
    expect(sentences.length).toBe(2);
    const firstSentenceTokens = tokens.filter((t) => t.sentenceIndex === 0);
    const secondSentenceTokens = tokens.filter((t) => t.sentenceIndex === 1);
    expect(firstSentenceTokens.map((t) => t.text)).toEqual(['আমি', 'বই', 'পড়ি']);
    expect(secondSentenceTokens.map((t) => t.text)).toEqual(['তুমি', 'কী', 'করো']);
  });

  it('splits sentences across newlines', () => {
    const { sentences } = tokenizePassage('আমি বই পড়ি।\nতুমি কী করো?', 'bn-IN');
    expect(sentences.length).toBe(2);
  });

  it('emits absolute char offsets that slice back to original token text', () => {
    const passage = 'আমি ভাত খাই।';
    const { tokens } = tokenizePassage(passage, 'bn-IN');
    for (const tok of tokens) {
      expect(passage.slice(tok.start, tok.end)).toBe(tok.text);
    }
  });

  it('handles a passage with no terminator as one sentence', () => {
    const { sentences, tokens } = tokenizePassage('একটি ছোট বাক্য কোনো বিরাম নেই', 'bn-IN');
    expect(sentences.length).toBe(1);
    expect(tokens.length).toBe(6);
  });

  it('handles mixed Bangla + Latin scripts in one sentence', () => {
    const { tokens } = tokenizePassage('আমি Python শিখছি।', 'bn-IN');
    expect(tokens.map((t) => t.text)).toEqual(['আমি', 'Python', 'শিখছি']);
  });
});

describe('tokenizePassage — UAX #29 word-internal punctuation (regex fallback path)', () => {
  // These cases exercise the regex (whitespace-script branch). When the
  // Intl.Segmenter path is active, results may differ slightly but should
  // still keep contractions together — Node's segmenter does.

  it("keeps English contractions together: don't", () => {
    const { tokens } = tokenizePassage("Why don't you go?", 'en');
    expect(tokens.map((t) => t.text)).toContain("don't");
  });

  it('keeps curly apostrophe contractions together: we’re', () => {
    const { tokens } = tokenizePassage('We’re home.', 'en');
    expect(tokens.map((t) => t.text)).toContain('We’re');
  });

  it("keeps French elisions together: l'avenir", () => {
    const { tokens } = tokenizePassage("Voilà l'avenir.", 'fr');
    expect(tokens.map((t) => t.text)).toContain("l'avenir");
  });

  it('keeps numeric thousand separators together: 1,000', () => {
    const { tokens } = tokenizePassage('Cost: 1,000 dollars.', 'en');
    expect(tokens.map((t) => t.text)).toContain('1,000');
  });

  it('keeps decimal points together: 3.14', () => {
    const { tokens } = tokenizePassage('Pi is 3.14 approx.', 'en');
    expect(tokens.map((t) => t.text)).toContain('3.14');
  });

  it('still BREAKS at hyphens per UAX #29 default', () => {
    const { tokens } = tokenizePassage('A well-known fact.', 'en');
    const words = tokens.map((t) => t.text);
    expect(words).toContain('well');
    expect(words).toContain('known');
    expect(words).not.toContain('well-known');
  });
});

describe('tokenizePassage — Spanish', () => {
  it('tokenizes Spanish with question mark sentence boundaries', () => {
    const { sentences, tokens } = tokenizePassage('¿Cómo estás? Estoy bien.', 'es-MX');
    expect(sentences.length).toBe(2);
    expect(tokens.map((t) => t.text)).toContain('Cómo');
    expect(tokens.map((t) => t.text)).toContain('estás');
    expect(tokens.map((t) => t.text)).toContain('bien');
  });
});

describe('tokenizePassage — empty / edge', () => {
  it('returns empty arrays for empty input', () => {
    const { sentences, tokens } = tokenizePassage('', 'bn-IN');
    expect(sentences).toEqual([]);
    expect(tokens).toEqual([]);
  });

  it('emits no tokens for punctuation-only input', () => {
    const { tokens } = tokenizePassage('।।।  ?', 'bn-IN');
    expect(tokens).toEqual([]);
  });
});

describe('capSentenceAroundToken', () => {
  it('returns the original sentence when under the cap', () => {
    const passage = 'আমি ভাত খাই।';
    const { sentences, tokens } = tokenizePassage(passage, 'bn-IN');
    const sentence = sentences[0]!;
    const token = tokens[1]!;
    expect(capSentenceAroundToken(passage, sentence, token)).toBe(sentence.text);
  });

  it('caps a long Bangla sentence around the tapped token', () => {
    const filler = 'বিরাম '.repeat(100);
    const passage = `${filler}ক্ষমা ${filler}`;
    const tokenStart = filler.length;
    const sentence = { text: passage, start: 0, end: passage.length, tokens: [] };
    const token = {
      text: 'ক্ষমা',
      start: tokenStart,
      end: tokenStart + 'ক্ষমা'.length,
      sentenceIndex: 0,
      isWordLike: true as const,
    };
    const result = capSentenceAroundToken(passage, sentence, token);
    expect(result.length).toBeLessThan(passage.length);
    expect(result).toContain('ক্ষমা');
  });
});

describe('Indic-segmenter probe and fallback', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    _resetIndicProbeForTests();
  });

  it('reports the probe as working in Node (we ship full ICU)', () => {
    expect(indicSegmenterWorks()).toBe(true);
  });

  it('falls back to the regex when Intl.Segmenter drops Indic words (simulated Firefox)', () => {
    // Simulate the Firefox bug: Intl.Segmenter for bn-IN drops তথা.
    const realSegmenter = Intl.Segmenter;
    const FakeSegmenter = vi.spyOn(Intl, 'Segmenter').mockImplementation(function (
      this: unknown,
      locale,
      options
    ) {
      const real = new realSegmenter(locale, options);
      if (options?.granularity === 'word' && String(locale).startsWith('bn')) {
        return {
          segment: (input: string) => {
            // Drop any segment whose text is তথা — mimicking the bug.
            const segs = [...real.segment(input)];
            return segs.filter((s) => s.segment !== 'তথা')[Symbol.iterator]();
          },
        } as unknown as Intl.Segmenter;
      }
      return real;
    });
    _resetIndicProbeForTests();
    expect(indicSegmenterWorks()).toBe(false);

    // tokenizePassage should now use the regex path and recover তথা.
    const { tokens } = tokenizePassage('কাব্য তথা সাহিত্য', 'bn-IN');
    expect(tokens.map((t) => t.text)).toEqual(['কাব্য', 'তথা', 'সাহিত্য']);

    FakeSegmenter.mockRestore();
  });

  it('uses Intl.Segmenter for CJK passages even if Indic probe is broken (regex would collapse runs)', () => {
    // Simulate broken Indic + CJK passage. Regex would collapse "中国学生"
    // into a single token; Intl.Segmenter should split it.
    const realSegmenter = Intl.Segmenter;
    const spy = vi.spyOn(Intl, 'Segmenter').mockImplementation(function (
      this: unknown,
      locale,
      options
    ) {
      const real = new realSegmenter(locale, options);
      if (options?.granularity === 'word' && String(locale).startsWith('bn')) {
        return {
          segment: (input: string) =>
            [...real.segment(input)].filter((s) => s.segment !== 'তথা')[Symbol.iterator](),
        } as unknown as Intl.Segmenter;
      }
      return real;
    });
    _resetIndicProbeForTests();
    expect(indicSegmenterWorks()).toBe(false);

    // Chinese passage. Node's Intl.Segmenter handles it.
    const { tokens } = tokenizePassage('我是学生', 'zh-CN');
    // Multiple tokens, NOT one giant "我是学生".
    expect(tokens.length).toBeGreaterThan(1);
    expect(tokens.map((t) => t.text).join('')).toContain('学生');
    spy.mockRestore();
  });

  it('uses Intl.Segmenter (not regex) for non-Indic passages even if Indic probe is broken', () => {
    // Force the probe to "broken" state without breaking real Segmenter.
    const realSegmenter = Intl.Segmenter;
    const spy = vi.spyOn(Intl, 'Segmenter').mockImplementation(function (
      this: unknown,
      locale,
      options
    ) {
      const real = new realSegmenter(locale, options);
      if (options?.granularity === 'word' && String(locale).startsWith('bn')) {
        return {
          segment: (input: string) =>
            [...real.segment(input)].filter((s) => s.segment !== 'তথা')[Symbol.iterator](),
        } as unknown as Intl.Segmenter;
      }
      return real;
    });
    _resetIndicProbeForTests();
    expect(indicSegmenterWorks()).toBe(false);

    // Spanish passage — no Indic chars, so regex path NOT taken.
    const { tokens } = tokenizePassage('¿Cómo estás? Estoy bien.', 'es-MX');
    expect(tokens.map((t) => t.text)).toContain('Cómo');
    expect(tokens.map((t) => t.text)).toContain('estás');
    spy.mockRestore();
  });
});

describe('alignTranslations', () => {
  it('keeps a multi-paragraph translation valid and on the right sentences', () => {
    // Intl.Segmenter yields a separate "\n" sentence per blank line.
    const { sentences } = tokenizePassage('One.\n\nTwo.', 'en');
    const sent = translatableSentences(sentences);
    expect(sent).toEqual(['One.', 'Two.']);
    const aligned = alignTranslations(sentences, sent, ['Uno.', 'Dos.']);
    expect(aligned).not.toBeNull();
    expect(aligned!.filter(Boolean)).toEqual(['Uno.', 'Dos.']);
    expect(aligned![sentences.length - 1]).toBe('Dos.');
  });
});
