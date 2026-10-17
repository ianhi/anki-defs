export interface KnownShare {
  /** Whole percent of running word tokens that are known. */
  pct: number;
  knownTokens: number;
  totalTokens: number;
}

/**
 * Share of the passage's RUNNING words (repeats count each time) that are known: a token is
 * unknown when its surface, lowercased, is in `unknownSurfaces` (the comprehensibility check
 * works on unique forms). This is the same measure as a story's target %. Null for no words.
 */
export function runningKnownShare(
  tokens: ReadonlyArray<{ text: string }>,
  unknownSurfaces: ReadonlySet<string>
): KnownShare | null {
  if (tokens.length === 0) return null;
  const unknownTokens = tokens.filter((t) => unknownSurfaces.has(t.text.toLowerCase())).length;
  const knownTokens = tokens.length - unknownTokens;
  return {
    pct: Math.round((knownTokens / tokens.length) * 100),
    knownTokens,
    totalTokens: tokens.length,
  };
}
