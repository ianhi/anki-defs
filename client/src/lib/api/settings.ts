import type { Settings, PlatformInfo, ApiTokenResponse } from 'shared';
import { fetchJson } from './core';

// Platform API
export const platformApi = {
  get: () => fetchJson<PlatformInfo>('/platform'),
};

// Settings API
export const settingsApi = {
  get: () => fetchJson<Settings>('/settings'),
  update: (settings: Partial<Settings>) =>
    fetchJson<Settings>('/settings', {
      method: 'PUT',
      body: JSON.stringify(settings),
    }),
};

// API token management (the server answers loopback peers only; others get a 403)
export const authApi = {
  getToken: () => fetchJson<ApiTokenResponse>('/auth/token'),
  setToken: (body: { token: string } | { rotate: true }) =>
    fetchJson<ApiTokenResponse>('/auth/token', { method: 'POST', body: JSON.stringify(body) }),
};
