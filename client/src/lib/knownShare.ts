export interface KnownShare {
  /** Whole percent of running word tokens that are known. */
  pct: number;
  knownTokens: number;
  totalTokens: number;
}

/**
 * Share of the passage's RUNNING words (repeats count each time) that are known: a token is
 * unknown when its surface, lowercased, is in `unknownSurfaces` (the comprehensibility check
 * works on unique forms). Name tokens (`nameSurfaces`) are left out of both counts. This is
 * the same measure as a story's target %. Null for no words.
 */
export function runningKnownShare(
  tokens: ReadonlyArray<{ text: string }>,
  unknownSurfaces: ReadonlySet<string>,
  nameSurfaces: ReadonlySet<string> = new Set()
): KnownShare | null {
  const counted = tokens.filter((t) => !nameSurfaces.has(t.text.toLowerCase()));
  if (counted.length === 0) return null;
  const unknownTokens = counted.filter((t) => unknownSurfaces.has(t.text.toLowerCase())).length;
  const knownTokens = counted.length - unknownTokens;
  return {
    pct: Math.round((knownTokens / counted.length) * 100),
    knownTokens,
    totalTokens: counted.length,
  };
}
