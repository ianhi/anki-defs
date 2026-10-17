import type { CircuitStatus, UsageRange, UsageSeriesResponse } from 'shared';
import { fetchJson } from './core';

// Cost circuit breaker + usage dashboard
export const costApi = {
  getCircuit: () => fetchJson<CircuitStatus>('/ai/circuit'),

  resetCircuit: () =>
    fetchJson<{ ok: boolean; status: CircuitStatus }>('/ai/circuit/reset', {
      method: 'POST',
    }),

  getUsageSeries: (range: UsageRange) =>
    fetchJson<UsageSeriesResponse>(`/usage/series?range=${range}`),
};
