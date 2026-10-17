import { describe, it, expect } from 'vitest';
import { formatCost, formatTotalCost } from './utils';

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
