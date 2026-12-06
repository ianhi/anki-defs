import { create } from 'zustand';
import type { TokenUsage, UsageTotals } from 'shared';
import { isUnpriced } from '@/lib/utils';
import { computeCost } from 'shared';
import { USAGE_CHANGED_EVENT } from '@/lib/api/core';
import { sessionApi } from '@/lib/api/session';
import { createLogger } from '@/lib/logger';

const log = createLogger('Usage');

const EMPTY: UsageTotals = {
  totalInputTokens: 0,
  totalCachedInputTokens: 0,
  totalOutputTokens: 0,
  totalCost: 0,
  requestCount: 0,
  unpricedCount: 0,
};

interface TokenUsageState {
  /** Since local midnight on the server. */
  today: UsageTotals;
  /** Since the last reset. */
  lifetime: UsageTotals;
  loaded: boolean;
  addUsage: (usage: TokenUsage) => void;
  reset: () => void;
  fetchUsage: () => Promise<void>;
}

function add(totals: UsageTotals, usage: TokenUsage): UsageTotals {
  return {
    totalInputTokens: totals.totalInputTokens + usage.inputTokens,
    totalCachedInputTokens: totals.totalCachedInputTokens + (usage.cachedInputTokens ?? 0),
    totalOutputTokens: totals.totalOutputTokens + usage.outputTokens,
    totalCost: totals.totalCost + computeCost(usage),
    unpricedCount: totals.unpricedCount + (isUnpriced(usage) ? 1 : 0),
    requestCount: totals.requestCount + 1,
  };
}

export const useTokenUsage = create<TokenUsageState>()((set) => ({
  today: EMPTY,
  lifetime: EMPTY,
  loaded: false,

  // A streamed usage event happened just now, so it belongs to both windows.
  addUsage: (usage) =>
    set((state) => ({ today: add(state.today, usage), lifetime: add(state.lifetime, usage) })),

  reset: () => {
    set({ today: EMPTY, lifetime: EMPTY });
    sessionApi.resetUsage().catch((err) => {
      log.error('Failed to reset server usage:', err);
    });
  },

  fetchUsage: async () => {
    try {
      const { today, lifetime } = await sessionApi.getUsage();
      set({ today, lifetime, loaded: true });
    } catch (err) {
      log.error('Failed to fetch usage from server:', err);
      set({ loaded: true });
    }
  },
}));

// Fetch server-side usage on startup
useTokenUsage.getState().fetchUsage();

// Every paid request fires USAGE_CHANGED_EVENT when it settles (lib/api/core.ts:
// the end of any SSE stream, paidRequest for the rest). Refetching folds in spend
// the client never saw as a streamed usage event (card audio, TTS speak, a call
// that failed after the provider charged).
if (typeof window !== 'undefined') {
  window.addEventListener(USAGE_CHANGED_EVENT, () => {
    void useTokenUsage.getState().fetchUsage();
  });
}
