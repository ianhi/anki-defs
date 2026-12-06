import type { TtsVoiceInfo } from 'shared';
import { API_BASE, fetchJson, paidRequest, throwHttpError } from './core';

export type { TtsVoiceInfo };

export const ttsApi = {
  check: (params?: { provider?: string; language?: string }) => {
    const qs = new URLSearchParams();
    if (params?.provider) qs.set('provider', params.provider);
    if (params?.language) qs.set('language', params.language);
    const query = qs.toString();
    return fetchJson<{ available: boolean; error?: string; voiceCount?: number }>(
      `/tts/check${query ? `?${query}` : ''}`
    );
  },
  getProviders: () => fetchJson<{ providers: TtsProviderInfo[] }>('/tts/providers'),
  /** Server-generated (paid, cached) audio for one clip. Call only from an explicit click; never retried. */
  speak: (body: {
    text: string;
    language: string;
    seedText: string;
    /** Settings voice preview: this exact voice instead of the note's seeded pick. */
    voice?: string;
  }): Promise<Blob> =>
    paidRequest(
      (async () => {
        const response = await fetch(`${API_BASE}/tts/speak`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        });
        if (!response.ok) await throwHttpError(response);
        return response.blob();
      })()
    ),
  /** Voices a provider offers for `locale`; `model` (OpenRouter) lists the draft model's voices. */
  getVoices: (provider: string, locale: string, model?: string) => {
    const qs = new URLSearchParams({ provider, locale });
    if (model) qs.set('model', model);
    return fetchJson<{ voices: TtsVoiceInfo[] }>(`/tts/voices?${qs.toString()}`);
  },
};

export interface TtsProviderConfigField {
  key: string;
  label: string;
  type: 'string' | 'url' | 'secret' | 'select';
  placeholder?: string;
  options?: string[];
  optionLabels?: Record<string, string>;
  required?: boolean;
  help?: string;
}

export interface TtsProviderInfo {
  id: string;
  displayName: string;
  supportedLanguages: string[] | '*';
  requiresNetwork: boolean;
  available: boolean;
  configSchema: TtsProviderConfigField[];
}
