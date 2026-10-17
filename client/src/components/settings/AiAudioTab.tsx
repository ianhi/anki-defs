import { useRef, type ChangeEvent } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import type { Settings, TtsProviderId } from 'shared';
import { ttsApi } from '@/lib/api/tts';
import { useTtsProviders } from '@/hooks/useTtsProviders';
import { effectiveLocale } from '@/lib/languages';
import { createLogger } from '@/lib/logger';
import { Input } from '../ui/Input';
import { Select } from '../ui/Select';
import { Label } from '../ui/Label';
import { ModelPicker } from './ModelPicker';
import { ProviderBlock } from './ProviderBlock';
import { ttsVoicesKey } from './VoicePicker';
import type { SettingsTabProps } from './types';

const log = createLogger('AiAudio');

function openRouterModel(settings: Settings): string {
  const m = settings.ttsProviderConfig.openrouter?.model;
  return typeof m === 'string' ? m : '';
}

export function AiAudioTab({
  draft,
  update,
  keyringAvailable,
}: SettingsTabProps & { keyringAvailable: boolean }) {
  const queryClient = useQueryClient();
  const providers = useTtsProviders(draft.ttsEnabled);
  // The newest model the user picked; an older in-flight voice lookup must not apply.
  const latestModel = useRef('');

  /**
   * After the OpenRouter TTS model changes in the draft, keep only the voices the new model
   * offers for each OpenRouter language (the voice list is a free lookup, not a paid call).
   * A language whose list cannot be loaded is cleared to the model default rather than
   * left showing another model's voices.
   */
  const filterVoicesToModel = async (model: string) => {
    latestModel.current = model;
    const forModel = model || undefined;
    const locales = new Set(
      draft.languages
        .filter((e) => e.tts.provider === 'openrouter')
        .map((e) => effectiveLocale(e, draft._ttsEffective))
    );
    const offered = new Map<string, Set<string> | null>();
    await Promise.all(
      [...locales].map(async (locale) => {
        try {
          const data = await queryClient.fetchQuery({
            queryKey: ttsVoicesKey('openrouter', locale, forModel),
            queryFn: () => ttsApi.getVoices('openrouter', locale, forModel),
            staleTime: Infinity,
          });
          offered.set(locale, new Set(data.voices.map((v) => v.id)));
        } catch (err) {
          log.warn('Could not list voices for %s on %s: %s', locale, model, String(err));
          offered.set(locale, null);
        }
      })
    );
    if (latestModel.current !== model) return;
    update((prev) => ({
      languages: prev.languages.map((e) => {
        if (e.tts.provider !== 'openrouter') return e;
        const ids = offered.get(effectiveLocale(e, prev._ttsEffective));
        if (ids === undefined) return e;
        return {
          ...e,
          tts: { ...e.tts, voices: ids ? e.tts.voices.filter((v) => ids.has(v)) : [] },
        };
      }),
    }));
  };

  const onConfigChange = (providerId: TtsProviderId, next: Record<string, unknown>) => {
    const before = openRouterModel(draft);
    update((prev) => ({ ttsProviderConfig: { ...prev.ttsProviderConfig, [providerId]: next } }));
    if (
      providerId === 'openrouter' &&
      (typeof next.model === 'string' ? next.model : '') !== before
    ) {
      void filterVoicesToModel(typeof next.model === 'string' ? next.model : '');
    }
  };

  const defaultId = draft.ttsDefaultProvider;
  const inUse = new Set<string>(
    [defaultId, ...draft.languages.map((l) => l.tts.provider)].filter(Boolean) as string[]
  );

  return (
    <>
      <div className="space-y-2">
        <Label htmlFor="openrouter-key">OpenRouter API key</Label>
        <Input
          id="openrouter-key"
          type="password"
          value={draft.openRouterApiKey}
          onChange={(e: ChangeEvent<HTMLInputElement>) =>
            update({ openRouterApiKey: e.target.value })
          }
          placeholder="sk-or-..."
        />
      </div>
      <ModelPicker
        id="openrouter-model"
        label="Text model"
        capability="text"
        value={draft.openRouterModel}
        onChange={(v) => update({ openRouterModel: v })}
      />
      <ModelPicker
        id="openrouter-vision-model"
        label="Vision model (photo import)"
        capability="vision"
        value={draft.openRouterVisionModel}
        onChange={(v) => update({ openRouterVisionModel: v })}
      />

      {!keyringAvailable && (
        <p className="text-xs text-yellow-600 dark:text-yellow-400">
          No system keyring detected — API keys stored in local config file (your user only).
        </p>
      )}

      {/* Spoken audio: paid generation, same OpenRouter key as the models above */}
      <div className="space-y-3">
        <div className="flex items-center justify-between gap-3">
          <div>
            <Label htmlFor="tts-enabled">Spoken audio</Label>
            <p className="text-xs text-muted-foreground">
              Real voices for new cards (saved in Anki) and the speaker buttons. Audio is only made
              when you add a card or press a speaker button. Pick each language&apos;s provider and
              voices on the Languages tab.
            </p>
          </div>
          <input
            id="tts-enabled"
            type="checkbox"
            checked={draft.ttsEnabled}
            onChange={(e: ChangeEvent<HTMLInputElement>) =>
              update({ ttsEnabled: e.target.checked })
            }
            className="h-4 w-4 shrink-0 rounded border-input"
          />
        </div>

        {draft.ttsEnabled && (
          <>
            <div className="space-y-1">
              <Label htmlFor="tts-default-provider">Provider for newly added languages</Label>
              <Select
                id="tts-default-provider"
                value={defaultId}
                onChange={(e: ChangeEvent<HTMLSelectElement>) =>
                  update({ ttsDefaultProvider: e.target.value as TtsProviderId | '' })
                }
              >
                <option value="">None (browser voice only)</option>
                {(providers ?? [])
                  .filter((p) => p.available || p.id === defaultId)
                  .map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.displayName}
                    </option>
                  ))}
              </Select>
              <p className="text-xs text-muted-foreground">
                Only the starting choice for a language you add; existing languages keep theirs.
              </p>
            </div>

            {/* Model, key and test for each provider a language (or the default) uses */}
            {(providers ?? [])
              .filter((p) => inUse.has(p.id))
              .map((p) => (
                <div key={p.id} className="border-l-2 border-border pl-3 py-1">
                  <ProviderBlock
                    provider={p}
                    localSettings={draft}
                    update={update}
                    onConfigChange={onConfigChange}
                  />
                </div>
              ))}
          </>
        )}
      </div>
    </>
  );
}
