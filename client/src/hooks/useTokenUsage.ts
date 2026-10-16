import { create } from 'zustand';
import type { TokenUsage } from 'shared';
import { isUnpriced } from '@/lib/utils';
import { computeCost } from 'shared';
import { USAGE_CHANGED_EVENT, sessionApi } from '@/lib/api';
import { createLogger } from '@/lib/logger';

const log = createLogger('Usage');

interface TokenUsageState {
  totalInputTokens: number;
  totalOutputTokens: number;
  totalCost: number;
  unpricedCount: number;
  requestCount: number;
  loaded: boolean;
  addUsage: (usage: TokenUsage) => void;
  reset: () => void;
  fetchUsage: () => Promise<void>;
}

export const useTokenUsage = create<TokenUsageState>()((set) => ({
  totalInputTokens: 0,
  totalOutputTokens: 0,
  totalCost: 0,
  unpricedCount: 0,
  requestCount: 0,
  loaded: false,

  addUsage: (usage) =>
    set((state) => ({
      totalInputTokens: state.totalInputTokens + usage.inputTokens,
      totalOutputTokens: state.totalOutputTokens + usage.outputTokens,
      totalCost: state.totalCost + computeCost(usage),
      unpricedCount: state.unpricedCount + (isUnpriced(usage) ? 1 : 0),
      requestCount: state.requestCount + 1,
    })),

  reset: () => {
    set({
      totalInputTokens: 0,
      totalOutputTokens: 0,
      totalCost: 0,
      unpricedCount: 0,
      requestCount: 0,
    });
    sessionApi.resetUsage().catch((err) => {
      log.error('Failed to reset server usage:', err);
    });
  },

  fetchUsage: async () => {
    try {
      const totals = await sessionApi.getUsage();
      set({ ...totals, loaded: true });
    } catch (err) {
      log.error('Failed to fetch usage from server:', err);
      set({ loaded: true });
    }
  },
}));

// Fetch server-side usage on startup
useTokenUsage.getState().fetchUsage();

// Server-side spend the client never sees as a streamed usage event (card audio,
// TTS speak) is folded in by refetching the totals.
if (typeof window !== 'undefined') {
  window.addEventListener(USAGE_CHANGED_EVENT, () => {
    void useTokenUsage.getState().fetchUsage();
  });
}
