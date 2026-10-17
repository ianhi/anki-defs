import { useState, type ChangeEvent } from 'react';
import { Loader2, CheckCircle, AlertTriangle } from 'lucide-react';
import { ttsApi, type TtsProviderConfigField, type TtsProviderInfo } from '@/lib/api/tts';
import type { Settings as SettingsType, TtsProviderId } from 'shared';
import { Input } from '../ui/Input';
import { Select } from '../ui/Select';
import { Label } from '../ui/Label';
import { Button } from '../ui/Button';

type TtsCheckState =
  | { status: 'idle' }
  | { status: 'checking' }
  | { status: 'ok' }
  | { status: 'error'; error: string };

// Top-level secret field name for each provider that needs an API key.

const PROVIDER_SECRET_FIELD: Record<string, keyof SettingsType | ''> = {
  google: 'ttsGoogleApiKey',
  mms: '',
  kurdishtts: 'kurdishttsApiKey',
  openrouter: '', // reuses the OpenRouter API key
};

// Per-provider placeholder shown in the comma-separated voices input.

function ProviderTestButton({
  providerId,
  language,
  disabled,
}: {
  providerId: string;
  language?: string;
  disabled?: boolean;
}) {
  const [check, setCheck] = useState<TtsCheckState>({ status: 'idle' });

  const run = async () => {
    setCheck({ status: 'checking' });
    try {
      const result = await ttsApi.check({ provider: providerId, language });
      setCheck(
        result.available
          ? { status: 'ok' }
          : { status: 'error', error: result.error ?? 'unavailable' }
      );
    } catch {
      setCheck({ status: 'error', error: 'Failed to reach server' });
    }
  };

  return (
    <div className="flex items-center gap-2">
      <Button variant="outline" size="sm" onClick={run} disabled={disabled}>
        {check.status === 'checking' ? <Loader2 className="h-3.5 w-3.5 animate-spin mr-1" /> : null}
        Test
      </Button>
      {check.status === 'ok' && (
        <span className="text-xs text-green-600 dark:text-green-400 flex items-center gap-1">
          <CheckCircle className="h-3.5 w-3.5" /> Available
        </span>
      )}
      {check.status === 'error' && (
        <span className="text-xs text-yellow-600 dark:text-yellow-400 flex items-center gap-1">
          <AlertTriangle className="h-3.5 w-3.5" />
          <span className="truncate max-w-[28ch]" title={check.error}>
            {check.error}
          </span>
        </span>
      )}
    </div>
  );
}

function ProviderConfigForm({
  schema,
  values,
  onChange,
}: {
  schema: TtsProviderConfigField[];
  values: Record<string, unknown>;
  onChange: (next: Record<string, unknown>) => void;
}) {
  if (schema.length === 0) return null;
  return (
    <div className="space-y-2 pl-3 border-l border-border">
      {schema.map((field) => {
        const id = `tts-cfg-${field.key}`;
        const current = (values[field.key] ?? '') as string;
        const update = (v: string) => onChange({ ...values, [field.key]: v });
        return (
          <div key={field.key} className="space-y-1">
            <Label htmlFor={id} className="text-xs">
              {field.label}
              {field.required ? <span className="text-red-500"> *</span> : null}
            </Label>
            {field.type === 'select' && field.options ? (
              <Select
                id={id}
                value={current}
                onChange={(e: ChangeEvent<HTMLSelectElement>) => update(e.target.value)}
              >
                <option value="">(default)</option>
                {field.options.map((opt) => (
                  <option key={opt} value={opt}>
                    {field.optionLabels?.[opt] ?? opt}
                  </option>
                ))}
              </Select>
            ) : (
              <Input
                id={id}
                type={field.type === 'secret' ? 'password' : 'text'}
                value={current}
                placeholder={field.placeholder}
                onChange={(e: ChangeEvent<HTMLInputElement>) => update(e.target.value)}
              />
            )}
            {field.help ? <p className="text-xs text-muted-foreground">{field.help}</p> : null}
          </div>
        );
      })}
    </div>
  );
}

export function ProviderBlock({
  provider,
  localSettings,
  update,
  onConfigChange,
}: {
  provider: TtsProviderInfo;
  localSettings: SettingsType;
  update: (patch: Partial<SettingsType>) => void;
  /** Config edit hook; AI & Audio uses it to filter voices when the OpenRouter model changes. */
  onConfigChange: (providerId: TtsProviderId, next: Record<string, unknown>) => void;
}) {
  const providerId = provider.id;
  const providerConfig = localSettings.ttsProviderConfig;
  const secretField = PROVIDER_SECRET_FIELD[providerId];
  const secretValue = secretField ? ((localSettings[secretField] as string) ?? '') : '';
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <span className="text-sm font-medium">{provider.displayName}</span>
        <ProviderTestButton providerId={providerId} disabled={!provider.available} />
      </div>

      {secretField ? (
        <div className="space-y-1">
          <Label htmlFor={`tts-secret-${providerId}`}>
            {providerId === 'google'
              ? 'Google Cloud TTS API key'
              : `${provider.displayName} API key`}
          </Label>
          <Input
            id={`tts-secret-${providerId}`}
            type="password"
            value={secretValue}
            onChange={(e: ChangeEvent<HTMLInputElement>) =>
              update({ [secretField]: e.target.value } as Partial<SettingsType>)
            }
            placeholder={
              providerId === 'kurdishtts' ? 'kurdishtts.com API key' : 'Google Cloud API key'
            }
          />
          {providerId === 'google' && (
            <p className="text-xs text-muted-foreground">
              Enable the{' '}
              <a
                href="https://console.cloud.google.com/apis/library/texttospeech.googleapis.com"
                target="_blank"
                rel="noreferrer"
                className="underline"
              >
                Cloud Text-to-Speech API
              </a>{' '}
              on the key&apos;s Google Cloud project. This is separate from your OpenRouter key.
            </p>
          )}
        </div>
      ) : null}

      {providerId === 'openrouter' && (
        <p className="text-xs text-muted-foreground">Uses your OpenRouter API key (above).</p>
      )}

      <ProviderConfigForm
        schema={provider.configSchema}
        values={
          (providerConfig[providerId as TtsProviderId] as Record<string, unknown> | undefined) ?? {}
        }
        onChange={(next) => onConfigChange(providerId as TtsProviderId, next)}
      />
    </div>
  );
}
