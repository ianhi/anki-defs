import { describe, it, expect } from 'vitest';
import { formatCost, formatTotalCost, markdownBoldToHtml, sentenceToCloze } from './utils';

describe('cost formatting with unpriced calls', () => {
  const base = { inputTokens: 10, outputTokens: 5, provider: 'openrouter' };

  it('shows a dash, not $0, for an unpriced call', () => {
    expect(formatCost({ ...base, cost: null, priced: false })).toBe('—');
  });

  it('prefers the server-reported cost over registry pricing', () => {
    expect(formatCost({ ...base, cost: 0.0123, priced: true })).toBe('$0.012');
  });

  it('says so when a total includes unpriced calls', () => {
    expect(formatTotalCost(0.42, 3)).toBe('$0.42 + 3 unpriced');
    expect(formatTotalCost(0, 2)).toBe('2 unpriced');
    expect(formatTotalCost(0.42, 0)).toBe('$0.42');
    expect(formatTotalCost(0, 0)).toBeNull();
  });
});

describe('markdownBoldToHtml', () => {
  it('converts single bold marker to HTML', () => {
    expect(markdownBoldToHtml('hello **world** there')).toBe('hello <b>world</b> there');
  });

  it('converts multiple bold markers to HTML', () => {
    expect(markdownBoldToHtml('**a** and **b**')).toBe('<b>a</b> and <b>b</b>');
  });

  it('escapes HTML in non-bold parts', () => {
    expect(markdownBoldToHtml('<script> **word**')).toBe('&lt;script&gt; <b>word</b>');
  });

  it('works with Bangla text', () => {
    expect(markdownBoldToHtml('মেয়েটা **কাঁদছে**।')).toBe('মেয়েটা <b>কাঁদছে</b>।');
  });
});

describe('sentenceToCloze', () => {
  it('wraps bold markers in cloze syntax', () => {
    const { text, count } = sentenceToCloze('I am **going** to the **market**.');
    expect(text).toBe('I am {{c1::going}} to the {{c2::market}}.');
    expect(count).toBe(2);
  });

  it('returns text unchanged when there are no markers', () => {
    const { text, count } = sentenceToCloze('plain text');
    expect(text).toBe('plain text');
    expect(count).toBe(0);
  });
});
