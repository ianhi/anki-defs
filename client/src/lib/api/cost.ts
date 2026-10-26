import type { CircuitStatus, ModelPricesResponse, UsageRange, UsageSeriesResponse } from 'shared';
import { fetchJson } from './core';

// Cost circuit breaker + usage dashboard
export const costApi = {
  getCircuit: () => fetchJson<CircuitStatus>('/ai/circuit'),

  resetCircuit: () =>
    fetchJson<{ ok: boolean; status: CircuitStatus }>('/ai/circuit/reset', {
      method: 'POST',
    }),

  getModelPrices: () => fetchJson<ModelPricesResponse>('/models/prices'),

  getUsageSeries: (range: UsageRange) =>
    fetchJson<UsageSeriesResponse>(`/usage/series?range=${range}`),
};
