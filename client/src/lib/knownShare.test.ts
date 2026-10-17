import { describe, it, expect } from 'vitest';
import { runningKnownShare } from './knownShare';

describe('runningKnownShare', () => {
  it('counts repeats: each running word weighs once per occurrence', () => {
    const tokens = ['the', 'cat', 'the', 'the', 'Zog', 'zog'].map((text) => ({ text }));
    // 2 unknown running tokens (case-insensitive) of 6 -> 67%, not 1 unique of 3 -> 67% by luck:
    // use a fixture where the two measures differ.
    expect(runningKnownShare(tokens, new Set(['zog']))).toEqual({
      pct: 67,
      knownTokens: 4,
      totalTokens: 6,
    });
    const skewed = ['a', 'a', 'a', 'a', 'b'].map((text) => ({ text }));
    // unique measure would say 50%; running says 80%.
    expect(runningKnownShare(skewed, new Set(['b']))?.pct).toBe(80);
  });

  it('is null for an empty passage', () => {
    expect(runningKnownShare([], new Set())).toBeNull();
  });
});
