import { describe, it, expect, beforeEach } from 'vitest';
import { useTokenUsage } from './useTokenUsage';
import type { TokenUsage } from 'shared';

describe('useTokenUsage store', () => {
  beforeEach(() => {
    // Reset store to initial state before each test
    useTokenUsage.getState().reset();
  });

  it('addUsage accumulates input and output tokens', () => {
    const usage: TokenUsage = {
      inputTokens: 100,
      outputTokens: 50,
      provider: 'gemini',
    };

    useTokenUsage.getState().addUsage(usage);
    const state = useTokenUsage.getState();

    expect(state.lifetime.totalInputTokens).toBe(100);
    expect(state.lifetime.totalOutputTokens).toBe(50);
    expect(state.lifetime.requestCount).toBe(1);
    expect(state.today.requestCount).toBe(1); // a live event counts for today and lifetime
  });

  it('addUsage calculates cost for known models', () => {
    const usage: TokenUsage = {
      inputTokens: 1_000_000,
      outputTokens: 1_000_000,
      provider: 'gemini',
      model: 'google/gemini-2.5-flash-lite',
    };

    useTokenUsage.getState().addUsage(usage);
    const state = useTokenUsage.getState();

    // google/gemini-2.5-flash-lite: input=$0.1/M, output=$0.4/M
    // Cost = (1M * 0.1 + 1M * 0.4) / 1M = 0.5
    expect(state.lifetime.totalCost).toBeCloseTo(0.5);
  });

  it('addUsage reports zero cost for unknown models', () => {
    const usage: TokenUsage = {
      inputTokens: 1_000_000,
      outputTokens: 1_000_000,
      provider: 'openrouter',
      model: 'unknown-model-xyz',
    };

    useTokenUsage.getState().addUsage(usage);
    expect(useTokenUsage.getState().lifetime.totalCost).toBe(0);
  });

  it('addUsage reports zero cost when model is undefined', () => {
    const usage: TokenUsage = {
      inputTokens: 500,
      outputTokens: 200,
      provider: 'claude',
    };

    useTokenUsage.getState().addUsage(usage);
    expect(useTokenUsage.getState().lifetime.totalCost).toBe(0);
  });

  it('counts unpriced calls instead of treating them as free', () => {
    useTokenUsage.getState().addUsage({
      inputTokens: 10,
      outputTokens: 5,
      provider: 'openrouter',
      model: 'x/custom',
      cost: null,
      priced: false,
    });
    const state = useTokenUsage.getState();
    expect(state.lifetime.unpricedCount).toBe(1);
    expect(state.lifetime.totalCost).toBe(0);
  });

  it('reset clears all accumulated state', () => {
    const { addUsage } = useTokenUsage.getState();

    addUsage({ inputTokens: 100, outputTokens: 50, provider: 'gemini', model: 'gemini-2.0-flash' });
    addUsage({ inputTokens: 200, outputTokens: 75, provider: 'claude' });

    useTokenUsage.getState().reset();
    const state = useTokenUsage.getState();

    expect(state.lifetime.totalInputTokens).toBe(0);
    expect(state.lifetime.totalOutputTokens).toBe(0);
    expect(state.lifetime.totalCost).toBe(0);
    expect(state.lifetime.requestCount).toBe(0);
  });

  it('cost accumulates correctly across multiple requests', () => {
    const { addUsage } = useTokenUsage.getState();

    // google/gemini-2.5-flash-lite: input=$0.1/M, output=$0.4/M
    addUsage({
      inputTokens: 500_000,
      outputTokens: 500_000,
      provider: 'openrouter',
      model: 'google/gemini-2.5-flash-lite',
    });
    // Cost = (500k * 0.1 + 500k * 0.4) / 1M = 0.25

    // google/gemma-4-31b-it: input=$0.09/M, output=$0.34/M
    addUsage({
      inputTokens: 1_000_000,
      outputTokens: 1_000_000,
      provider: 'openrouter',
      model: 'google/gemma-4-31b-it',
    });
    // Cost = (1M * 0.09 + 1M * 0.34) / 1M = 0.43

    const state = useTokenUsage.getState();
    expect(state.lifetime.totalCost).toBeCloseTo(0.68);
  });
});
