import type { UsageSummary, SessionState, SessionCard, PendingCard } from 'shared';
import { fetchJson } from './core';

// Session API
export const sessionApi = {
  getState: () => fetchJson<SessionState>('/session'),

  addCard: (card: SessionCard) =>
    fetchJson<{ success: boolean }>('/session/cards', {
      method: 'POST',
      body: JSON.stringify(card),
    }),

  removeCard: (id: string) =>
    fetchJson<{ success: boolean }>(`/session/cards/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    }),

  addPending: (card: PendingCard) =>
    fetchJson<{ success: boolean }>('/session/pending', {
      method: 'POST',
      body: JSON.stringify(card),
    }),

  removePending: (id: string) =>
    fetchJson<{ success: boolean }>(`/session/pending/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    }),

  promotePending: (id: string, noteId: number) =>
    fetchJson<{ success: boolean; card: SessionCard }>(
      `/session/pending/${encodeURIComponent(id)}/promote`,
      {
        method: 'POST',
        body: JSON.stringify({ noteId }),
      }
    ),

  clear: () =>
    fetchJson<{ success: boolean }>('/session/clear', {
      method: 'POST',
    }),

  getUsage: () => fetchJson<UsageSummary>('/session/usage'),

  resetUsage: () =>
    fetchJson<{ success: boolean }>('/session/usage/reset', {
      method: 'POST',
    }),

  getHistory: (params: { q?: string; limit?: number; offset?: number }) => {
    const searchParams = new URLSearchParams();
    if (params.q) searchParams.set('q', params.q);
    if (params.limit) searchParams.set('limit', String(params.limit));
    if (params.offset) searchParams.set('offset', String(params.offset));
    const qs = searchParams.toString();
    return fetchJson<{ items: SessionCard[]; total: number }>(
      `/session/history${qs ? `?${qs}` : ''}`
    );
  },
};
