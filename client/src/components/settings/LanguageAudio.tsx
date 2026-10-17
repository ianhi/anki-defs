import type { ChangeEvent } from 'react';
import { AlertTriangle, CheckCircle } from 'lucide-react';
import type { LanguageEntry, Settings, TtsProviderId } from 'shared';
import type { TtsProviderInfo } from '@/lib/api/tts';
import { effectiveLocale } from '@/lib/languages';
import { Label } from '../ui/Label';
import { Select } from '../ui/Select';
import { VoicePicker } from './VoicePicker';
import { providerSupports } from './providers';

/** The provider's configured model as shown read-only on a language card. */
function modelText(provider: TtsProviderInfo | undefined, settings: Settings): string | null {
  if (!provider) return null;
  const field = provider.configSchema.find((f) => f.key === 'model');
  if (!field) return null;
  const value = settings.ttsProviderConfig[provider.id as TtsProviderId]?.model;
  const id = typeof value === 'string' ? value : '';
  if (!id) return 'provider default';
  return field.optionLabels?.[id] ?? id;
}

/** One line from the server's own resolution; flagged stale while edits are unsaved. */
function WhatWillPlay({
  entry,
  settings,
  dirty,
}: {
  entry: LanguageEntry;
  settings: Settings;
  dirty: boolean;
}) {
  const e = settings._ttsEffective?.[entry.code];
  const missing = !e?.provider;
  const voices =
    e && e.voiceCount > 0
      ? ` · ${e.voiceCount} voice${e.voiceCount === 1 ? '' : 's'}`
      : ' · model default voice';
  return (
    <div className="min-h-9 space-y-0.5">
      <p
        className={`text-xs flex items-start gap-1.5 ${
          missing ? 'text-yellow-700 dark:text-yellow-400' : ''
        } ${dirty ? 'opacity-60' : ''}`}
      >
        {missing ? (
          <AlertTriangle className="h-3.5 w-3.5 mt-px shrink-0" />
        ) : (
          <CheckCircle className="h-3.5 w-3.5 mt-px shrink-0 text-green-600" />
        )}
        <span>
          <span className="font-medium">What will play: </span>
          {missing
            ? `browser voice only${e?.reason ? ` (${e.reason})` : ''}`
            : `${e.providerName ?? e.provider}${voices}`}
        </span>
      </p>
      {dirty && (
        <p className="text-xs text-muted-foreground pl-5">Stale: unsaved changes, press Save.</p>
      )}
    </div>
  );
}

/** The Audio block of a language card: provider, model (read-only), voices, preview. */
export function LanguageAudio({
  entry,
  settings,
  providers,
  dirty,
  onChange,
}: {
  entry: LanguageEntry;
  settings: Settings;
  /** undefined while the registry loads. */
  providers: TtsProviderInfo[] | undefined;
  dirty: boolean;
  onChange: (tts: LanguageEntry['tts']) => void;
}) {
  const { code, tts } = entry;
  const selectId = `lang-provider-${code}`;
  const provider = providers?.find((p) => p.id === tts.provider);
  const compatible = (providers ?? []).filter((p) => p.available && providerSupports(p, code));
  const currentListed = !tts.provider || compatible.some((p) => p.id === tts.provider);
  const model = tts.provider === 'openrouter' ? modelOf(settings) : undefined;
  const sample = settings._ttsEffective?.[code]?.sample ?? null;

  return (
    <div className="space-y-2">
      <Label htmlFor={selectId}>Audio</Label>
      {!settings.ttsEnabled && (
        <p className="text-xs text-muted-foreground">
          Spoken audio is off (AI &amp; Audio tab). These choices apply once it is on.
        </p>
      )}
      <Select
        id={selectId}
        value={tts.provider ?? ''}
        onChange={(e: ChangeEvent<HTMLSelectElement>) =>
          // Voices belong to a provider's model, so they never carry over.
          onChange({ provider: (e.target.value || null) as TtsProviderId | null, voices: [] })
        }
      >
        <option value="">Browser voice only</option>
        {!currentListed && tts.provider && (
          <option value={tts.provider}>
            {provider?.displayName ?? tts.provider} (unavailable)
          </option>
        )}
        {compatible.map((p) => (
          <option key={p.id} value={p.id}>
            {p.displayName}
          </option>
        ))}
      </Select>

      {tts.provider && (
        <>
          <p className="text-xs text-muted-foreground min-h-4">
            {modelText(provider, settings) !== null
              ? `Model: ${modelText(provider, settings)} (change in AI & Audio)`
              : ''}
          </p>
          <VoicePicker
            providerId={tts.provider}
            locale={effectiveLocale(entry, settings._ttsEffective)}
            model={model}
            selected={tts.voices}
            onChange={(voices) => onChange({ ...tts, voices })}
            previewLanguage={code}
            previewSample={sample}
          />
          {sample && (
            <p className="text-xs text-muted-foreground">
              Play buttons say a short sample with the saved model
              {dirty ? ' (save first to hear model changes)' : ''}; each voice costs a fraction of a
              cent once, then is reused.
            </p>
          )}
        </>
      )}

      <WhatWillPlay entry={entry} settings={settings} dirty={dirty} />
    </div>
  );
}

function modelOf(settings: Settings): string | undefined {
  const m = settings.ttsProviderConfig.openrouter?.model;
  return typeof m === 'string' && m ? m : undefined;
}
