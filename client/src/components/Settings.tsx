import { useEffect, useMemo, useState, type ChangeEvent } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  settingsApi,
  ttsApi,
  type TtsProviderInfo,
  type TtsProviderConfigField,
  type TtsVoiceInfo,
} from '@/lib/api';
import { useSettingsStore } from '@/hooks/useSettings';
import { useDecks, useLanguages, useNoteTypeHealth } from '@/hooks/useAnki';
import { Input } from './ui/Input';
import { Select } from './ui/Select';
import { Label } from './ui/Label';
import { Button } from './ui/Button';
import { Badge } from './ui/Badge';
import type {
  CardType,
  CustomLanguage,
  Settings as SettingsType,
  TtsProviderId,
  VocabCardTemplates,
} from 'shared';
import type { ModelCapability } from 'shared';
import { isCustomModel, findModel, modelOptionText, modelsWithCapability } from '@/lib/models';
import { Loader2, Volume2, X, Plus, Wrench, CheckCircle, AlertTriangle } from 'lucide-react';
import { ApiTokenSection } from './ApiTokenSection';
import { KeyringWarning } from './KeyringWarning';
import { LanguageDropdown } from './LanguageDropdown';
import { SpeakButton } from './SpeakButton';
import { clearHealthDismissals } from './NoteTypeHealth';
import { CHAT_STORAGE_KEY } from '@/lib/storage-keys';
import { useTheme, type Theme } from '@/hooks/useTheme';
import {
  getVoicesForLanguage,
  setVoiceByName,
  getCurrentVoiceName,
  speak,
  hasTTS,
} from '@/lib/tts';

type SettingsTab = 'ai' | 'anki' | 'preferences' | 'debug';

const THEME_OPTIONS: { value: Theme; label: string }[] = [
  { value: 'system', label: 'System' },
  { value: 'light', label: 'Light' },
  { value: 'dark', label: 'Dark' },
];

function ThemeSelector() {
  const { theme, setTheme } = useTheme();
  return (
    <div className="space-y-2">
      <Label>Theme</Label>
      <div className="flex gap-2">
        {THEME_OPTIONS.map((opt) => (
          <button
            key={opt.value}
            className={`px-3 py-1.5 text-sm rounded-md border transition-colors ${
              theme === opt.value
                ? 'bg-primary text-primary-foreground border-primary'
                : 'bg-background text-foreground border-input hover:bg-muted'
            }`}
            onClick={() => setTheme(opt.value)}
          >
            {opt.label}
          </button>
        ))}
      </div>
    </div>
  );
}

const TTS_PREVIEW_TEXT_BY_PREFIX: Record<string, string> = {
  bn: 'আমি বাজারে যাচ্ছি।',
  es: 'Hola, ¿cómo estás?',
  hi: 'नमस्ते, आप कैसे हैं?',
  ta: 'வணக்கம், எப்படி இருக்கிறீர்கள்?',
  fr: 'Bonjour, comment ça va?',
  de: 'Hallo, wie geht es dir?',
  ja: 'こんにちは、お元気ですか？',
  zh: '你好，你好吗？',
  ar: 'مرحبا، كيف حالك؟',
};

function previewTextFor(lang: string): string {
  const prefix = lang.split('-')[0]?.toLowerCase() ?? '';
  return TTS_PREVIEW_TEXT_BY_PREFIX[prefix] ?? 'Hello, how are you?';
}

function TtsVoicePicker() {
  const { settings, resolveDeckLanguage } = useSettingsStore();
  const activeLang = resolveDeckLanguage(settings.defaultDeck) ?? settings.targetLanguage;
  const voices = getVoicesForLanguage(activeLang);
  const [selectedVoice, setSelectedVoice] = useState(getCurrentVoiceName(activeLang) ?? '');
  const previewText = previewTextFor(activeLang);

  if (voices.length === 0) {
    return (
      <div className="space-y-2">
        <Label>Text-to-speech voice</Label>
        <p className="text-xs text-muted-foreground">
          No installed voice found for <span className="font-medium">{activeLang}</span>. Speech
          will fall back to whatever the OS chooses (often robotic). Install a system voice for this
          language, or set up cloud TTS in a future release.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-2">
      <Label htmlFor="tts-voice">Text-to-speech voice ({activeLang})</Label>
      <div className="flex gap-2 items-center">
        <Select
          id="tts-voice"
          value={selectedVoice}
          onChange={(e: ChangeEvent<HTMLSelectElement>) => {
            setVoiceByName(activeLang, e.target.value);
            setSelectedVoice(e.target.value);
          }}
          className="flex-1"
        >
          {voices.map((v) => (
            <option key={v.name} value={v.name}>
              {v.name} ({v.lang})
            </option>
          ))}
        </Select>
        <Button
          variant="outline"
          size="icon"
          onClick={() => speak(previewText, activeLang)}
          title="Preview voice"
        >
          <Volume2 className="h-4 w-4" />
        </Button>
      </div>
      <p className="text-xs text-muted-foreground">Preview: &ldquo;{previewText}&rdquo;</p>
    </div>
  );
}

function NoteTypeRepairButton() {
  const { data, isLoading } = useNoteTypeHealth();
  const [cleared, setCleared] = useState(false);
  const issueCount = data?.issues?.length ?? 0;

  return (
    <div className="space-y-2">
      <Label>Note type health</Label>
      <p className="text-xs text-muted-foreground">
        Check if your Anki note types have the latest templates, fields, and CSS.
      </p>
      <Button
        variant="outline"
        size="sm"
        disabled={isLoading}
        onClick={() => {
          clearHealthDismissals();
          setCleared(true);
        }}
      >
        <Wrench className="h-3.5 w-3.5 mr-1.5" />
        {cleared
          ? issueCount > 0
            ? `${issueCount} issue${issueCount > 1 ? 's' : ''} found — close settings to review`
            : 'All note types up to date'
          : 'Check for updates'}
      </Button>
    </div>
  );
}

function LanguageSection({
  localSettings,
  languages,
  decks,
  handleChange,
}: {
  localSettings: SettingsType & {
    targetLanguage?: string;
    deckLanguages?: Record<string, string>;
    customLanguages?: CustomLanguage[];
    ankiTtsLocaleByLanguage?: Record<string, string>;
  };
  languages: Array<{ code: string; name: string; nativeName: string }> | undefined;
  decks: string[] | undefined;
  handleChange: (
    key: string,
    value: string | boolean | string[] | Record<string, string> | CustomLanguage[]
  ) => void;
}) {
  const deckLanguages = localSettings.deckLanguages ?? {};
  const customLanguages = localSettings.customLanguages ?? [];
  const ankiTtsByLang = localSettings.ankiTtsLocaleByLanguage ?? {};

  const usedLangCodes = Array.from(new Set(Object.values(deckLanguages)));

  // For adding per-deck language entries
  const [newOverrideDeck, setNewOverrideDeck] = useState('');
  const [showCustomOverride, setShowCustomOverride] = useState<string | null>(null);
  const [overrideCustomName, setOverrideCustomName] = useState('');
  const [overrideCustomCode, setOverrideCustomCode] = useState('');

  const mappedDecks = new Set(Object.keys(deckLanguages));
  const availableDecks = decks?.filter((d) => !mappedDecks.has(d)) ?? [];

  const addCustomLanguage = (name: string, code: string): string => {
    if (!customLanguages.some((cl) => cl.code === code)) {
      handleChange('customLanguages', [...customLanguages, { code, name }]);
    }
    return code;
  };

  const handleOverrideCustomSave = (deck: string) => {
    if (overrideCustomName.trim() && overrideCustomCode.trim()) {
      const code = addCustomLanguage(overrideCustomName.trim(), overrideCustomCode.trim());
      handleChange('deckLanguages', { ...deckLanguages, [deck]: code });
      setShowCustomOverride(null);
      setOverrideCustomName('');
      setOverrideCustomCode('');
    }
  };

  const addDeckOverride = (deck: string, langCode: string) => {
    handleChange('deckLanguages', { ...deckLanguages, [deck]: langCode });
    setNewOverrideDeck('');
  };

  const removeDeckOverride = (deck: string) => {
    const updated = { ...deckLanguages };
    delete updated[deck];
    handleChange('deckLanguages', updated);
  };

  const languageLabel = (code: string) => {
    const serverLang = languages?.find((l) => l.code === code);
    if (serverLang) {
      return serverLang.nativeName
        ? `${serverLang.name} (${serverLang.nativeName})`
        : serverLang.name;
    }
    const custom = customLanguages.find((cl) => cl.code === code);
    return custom?.name ?? code;
  };

  return (
    <>
      {/* Deck Languages */}
      <div className="space-y-2">
        <Label>Deck languages</Label>
        <p className="text-xs text-muted-foreground">
          Set a language per deck. Subdecks inherit their parent deck&apos;s language automatically,
          so you only need to set the top-level deck.
        </p>

        {/* Existing overrides — language is editable inline */}
        {Object.entries(deckLanguages).map(([deck, langCode]) => (
          <div key={deck} className="flex items-center gap-2">
            <span className="text-sm truncate flex-shrink min-w-0" title={deck}>
              {deck}
            </span>
            <span className="text-muted-foreground text-sm flex-shrink-0">&rarr;</span>
            <LanguageDropdown
              value={langCode}
              languages={languages}
              customLanguages={customLanguages}
              onChange={(code) => handleChange('deckLanguages', { ...deckLanguages, [deck]: code })}
              onCustom={() => {
                setShowCustomOverride(deck);
                setOverrideCustomName('');
                setOverrideCustomCode('');
              }}
              className="flex-1 min-w-0"
            />
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7 flex-shrink-0"
              onClick={() => removeDeckOverride(deck)}
              title="Remove deck language"
            >
              <X className="h-3.5 w-3.5" />
            </Button>
          </div>
        ))}

        {/* Custom language inline form for override */}
        {showCustomOverride && (
          <div className="space-y-2 rounded-md border border-input p-3">
            <p className="text-xs font-medium">
              Custom language for &ldquo;{showCustomOverride}&rdquo;
            </p>
            <div className="flex gap-2">
              <Input
                placeholder="Language name"
                value={overrideCustomName}
                onChange={(e: ChangeEvent<HTMLInputElement>) =>
                  setOverrideCustomName(e.target.value)
                }
                className="flex-1"
              />
              <Input
                placeholder="Code (e.g. hi)"
                value={overrideCustomCode}
                onChange={(e: ChangeEvent<HTMLInputElement>) =>
                  setOverrideCustomCode(e.target.value)
                }
                className="w-28"
              />
            </div>
            <p className="text-xs text-yellow-600 dark:text-yellow-400">
              Custom languages use generic prompts without language-specific rules.
            </p>
            <div className="flex gap-2">
              <Button
                size="sm"
                onClick={() => handleOverrideCustomSave(showCustomOverride)}
                disabled={!overrideCustomName.trim() || !overrideCustomCode.trim()}
              >
                Add
              </Button>
              <Button size="sm" variant="outline" onClick={() => setShowCustomOverride(null)}>
                Cancel
              </Button>
            </div>
          </div>
        )}

        {/* Add new override row */}
        {availableDecks.length > 0 && !showCustomOverride && (
          <div className="flex items-center gap-2">
            <Select
              value={newOverrideDeck}
              onChange={(e: ChangeEvent<HTMLSelectElement>) => setNewOverrideDeck(e.target.value)}
              className="flex-1"
            >
              <option value="">Select deck...</option>
              {availableDecks.map((deck) => (
                <option key={deck} value={deck}>
                  {deck}
                </option>
              ))}
            </Select>
            {newOverrideDeck && (
              <>
                <span className="text-muted-foreground text-sm flex-shrink-0">&rarr;</span>
                <LanguageDropdown
                  value=""
                  languages={languages}
                  customLanguages={customLanguages}
                  onChange={(code) => addDeckOverride(newOverrideDeck, code)}
                  onCustom={() => {
                    setShowCustomOverride(newOverrideDeck);
                    setOverrideCustomName('');
                    setOverrideCustomCode('');
                  }}
                  className="flex-1"
                />
              </>
            )}
            {!newOverrideDeck && (
              <Button
                variant="outline"
                size="sm"
                className="flex-shrink-0"
                onClick={() => {
                  if (availableDecks.length > 0) setNewOverrideDeck(availableDecks[0] ?? '');
                }}
              >
                <Plus className="h-3.5 w-3.5 mr-1" />
                Add
              </Button>
            )}
          </div>
        )}
      </div>

      {usedLangCodes.length > 0 && (
        <div className="space-y-2">
          <Label>Anki TTS locale per language</Label>
          <p className="text-xs text-muted-foreground">
            Override the locale Anki passes to its built-in <code>{'{{tts}}'}</code> template tag —
            useful when your installed voices are tagged with a different region than the language
            (e.g. Mexican Spanish content but only <code>es_US</code> voices installed). Leave blank
            to use the language default. Format: <code>es_US</code> (with underscore).
          </p>
          {usedLangCodes.map((code) => (
            <div key={code} className="flex items-center gap-2">
              <span className="text-sm w-32 truncate" title={code}>
                {languageLabel(code)}
              </span>
              <span className="text-muted-foreground text-sm">&rarr;</span>
              <Input
                value={ankiTtsByLang[code] ?? ''}
                onChange={(e: ChangeEvent<HTMLInputElement>) => {
                  const next = { ...ankiTtsByLang };
                  if (e.target.value.trim()) {
                    next[code] = e.target.value.trim();
                  } else {
                    delete next[code];
                  }
                  handleChange('ankiTtsLocaleByLanguage', next);
                }}
                placeholder="(default)"
                className="flex-1"
              />
            </div>
          ))}
          <p className="text-xs text-muted-foreground">
            Changes apply to newly created cards. Existing note types update on next card creation.
          </p>
        </div>
      )}
    </>
  );
}

type TtsCheckState =
  | { status: 'idle' }
  | { status: 'checking' }
  | { status: 'ok' }
  | { status: 'error'; error: string };

// Top-level secret field name for each provider that needs an API key.
// Empty string means "no separate key needed".
const PROVIDER_SECRET_FIELD: Record<string, keyof SettingsType | ''> = {
  google: 'ttsGoogleApiKey',
  mms: '',
  kurdishtts: 'kurdishttsApiKey',
  openrouter: '', // reuses the OpenRouter API key
};

// Per-provider placeholder shown in the comma-separated voices input.
// Keep these short — examples, not exhaustive lists.
const VOICE_PLACEHOLDER: Record<string, string> = {
  google: 'e.g. en-US-Wavenet-B, en-US-Wavenet-D',
  kurdishtts: 'e.g. kurmanji_236, kurmanji_3',
  openrouter: 'e.g. sarah (ElevenLabs), eve (Grok)',
  mms: 'voice id (one per model variant)',
};
function voicePlaceholder(providerId: string): string {
  return VOICE_PLACEHOLDER[providerId] ?? 'voice ids (comma-separated)';
}

// Tier display order — Chirp3 HD first because it's what learners want.
// Categories not in this list sort alphabetically after.
const TIER_ORDER = [
  'Chirp3 HD',
  'Chirp HD',
  'Neural2',
  'Studio',
  'Polyglot',
  'News',
  'WaveNet',
  'Standard',
];

function tierRank(category: string): number {
  const idx = TIER_ORDER.indexOf(category);
  return idx === -1 ? TIER_ORDER.length : idx;
}

function genderBadge(gender: TtsVoiceInfo['gender']): string {
  if (gender === 'female') return '♀';
  if (gender === 'male') return '♂';
  return '';
}

interface VoicePickerProps {
  providerId: TtsProviderId;
  locale: string;
  selected: string[];
  onChange: (voices: string[]) => void;
  /** Language and short sentence for the per-voice preview buttons (click-only, paid, cached). */
  previewLanguage?: string;
  previewSample?: string | null;
}

// Curated 3F+3M pool, mirroring the deck-augment Spanish pipeline. Only
// surfaces when all six are available for the locale.
const CHIRP3_BALANCED_SET = ['Kore', 'Aoede', 'Sulafat', 'Charon', 'Fenrir', 'Orus'];

function VoicePicker({
  providerId,
  locale,
  selected,
  onChange,
  previewLanguage,
  previewSample,
}: VoicePickerProps) {
  const [expanded, setExpanded] = useState(providerId === 'openrouter');
  const [showRaw, setShowRaw] = useState(false);
  const { data, isLoading, isError } = useQuery({
    queryKey: ['tts-voices', providerId, locale],
    queryFn: () => ttsApi.getVoices(providerId, locale),
    enabled: expanded,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
  });

  const voices = useMemo(() => data?.voices ?? [], [data?.voices]);
  const selectedSet = useMemo(() => new Set(selected), [selected]);
  const toggle = (id: string) => {
    const next = selectedSet.has(id) ? selected.filter((v) => v !== id) : [...selected, id];
    onChange(next);
  };

  const { byCategory, categories } = useMemo(() => {
    const map = new Map<string, TtsVoiceInfo[]>();
    for (const v of voices) {
      const list = map.get(v.category) ?? [];
      list.push(v);
      map.set(v.category, list);
    }
    const cats = Array.from(map.keys()).sort((a, b) => {
      const r = tierRank(a) - tierRank(b);
      return r !== 0 ? r : a.localeCompare(b);
    });
    return { byCategory: map, categories: cats };
  }, [voices]);

  const { chirp3, balancedVoices } = useMemo(() => {
    const c = byCategory.get('Chirp3 HD') ?? [];
    return {
      chirp3: c,
      balancedVoices: c.filter((v) => CHIRP3_BALANCED_SET.includes(v.displayName)).map((v) => v.id),
    };
  }, [byCategory]);

  const pickBalanced = () => {
    if (balancedVoices.length === 0) return;
    const keepNonChirp3 = selected.filter((id) => !chirp3.some((v) => v.id === id));
    onChange([...keepNonChirp3, ...balancedVoices]);
  };

  const defaultVoice = voices.find((v) => v.isDefault);

  return (
    <div className="space-y-1">
      <p className="text-xs text-muted-foreground">
        {selected.length === 0
          ? `No voices picked: every card uses the default voice${defaultVoice ? ` (${defaultVoice.displayName})` : ''}.`
          : selected.length === 1
            ? '1 voice picked: every card uses it.'
            : `${selected.length} voices picked: each card gets one of them.`}
      </p>
      {selected.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {selected.map((id) => (
            <Badge key={id} variant="secondary" className="gap-1 font-normal px-1.5 py-0.5">
              {id}
              <button
                type="button"
                onClick={() => onChange(selected.filter((v) => v !== id))}
                className="opacity-60 hover:opacity-100"
                aria-label={`Remove ${id}`}
              >
                <X className="h-3 w-3" />
              </button>
            </Badge>
          ))}
        </div>
      )}

      <div className="flex items-center gap-2 text-xs">
        <button
          type="button"
          onClick={() => setExpanded((e) => !e)}
          className="text-primary underline-offset-2 hover:underline"
        >
          {expanded ? 'Hide voices' : 'Browse voices'}
        </button>
        <span className="text-muted-foreground">·</span>
        <button
          type="button"
          onClick={() => setShowRaw((s) => !s)}
          className="text-muted-foreground hover:underline"
        >
          {showRaw ? 'Hide raw' : 'Edit as text'}
        </button>
      </div>

      {showRaw && (
        <Input
          type="text"
          value={selected.join(', ')}
          onChange={(e: ChangeEvent<HTMLInputElement>) =>
            onChange(
              e.target.value
                .split(',')
                .map((v) => v.trim())
                .filter(Boolean)
            )
          }
          placeholder={voicePlaceholder(providerId)}
          className="text-xs"
        />
      )}

      {expanded && (
        <div className="rounded-md border border-border p-2 space-y-2">
          {isLoading && <p className="text-xs text-muted-foreground">Loading voices…</p>}
          {isError && (
            <p className="text-xs text-destructive">
              Couldn&apos;t load voices. Check your API key + provider availability.
            </p>
          )}
          {!isLoading && !isError && voices.length === 0 && (
            <p className="text-xs text-muted-foreground">
              No voices listed for <span className="font-mono">{locale}</span>. Use &quot;Edit as
              text&quot; to enter voice ids manually.
            </p>
          )}
          {balancedVoices.length === CHIRP3_BALANCED_SET.length && (
            <button
              type="button"
              onClick={pickBalanced}
              className="text-xs text-primary hover:underline"
            >
              Quick pick: balanced Chirp3 HD set (3F + 3M)
            </button>
          )}
          {categories.map((cat) => {
            const list = byCategory.get(cat) ?? [];
            const allIds = list.map((v) => v.id);
            const allSelected = allIds.every((id) => selectedSet.has(id));
            const toggleGroup = () => {
              if (allSelected) {
                onChange(selected.filter((id) => !allIds.includes(id)));
              } else {
                const union = new Set(selected);
                allIds.forEach((id) => union.add(id));
                onChange(Array.from(union));
              }
            };
            return (
              <div key={cat} className="space-y-1">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-medium">{cat}</span>
                  <button
                    type="button"
                    onClick={toggleGroup}
                    className="text-[10px] text-muted-foreground hover:underline"
                  >
                    {allSelected ? 'clear' : 'select all'}
                  </button>
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-x-3 gap-y-0.5">
                  {list.map((v) => (
                    <label
                      key={v.id}
                      className={`flex items-center gap-1.5 text-xs cursor-pointer rounded px-1 py-0.5 ${
                        selectedSet.has(v.id) ? 'bg-primary/10 font-medium' : ''
                      }`}
                      title={v.id}
                    >
                      <input
                        type="checkbox"
                        checked={selectedSet.has(v.id)}
                        onChange={() => toggle(v.id)}
                        className="h-3 w-3"
                      />
                      <span className="truncate flex-1">
                        {v.displayName}{' '}
                        <span className="text-muted-foreground">{genderBadge(v.gender)}</span>
                        {v.isDefault && (
                          <span className="ml-1 text-[10px] text-muted-foreground">(default)</span>
                        )}
                      </span>
                      {previewLanguage && previewSample ? (
                        <SpeakButton
                          text={previewSample}
                          language={previewLanguage}
                          seedText={previewSample}
                          voice={v.id}
                          title={`Hear ${v.displayName} (costs about half a cent per 10 plays)`}
                          className="h-5 w-5 shrink-0"
                        />
                      ) : null}
                    </label>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

function providerSupports(provider: TtsProviderInfo, languageCode: string): boolean {
  if (provider.supportedLanguages === '*') return true;
  if (provider.supportedLanguages.includes(languageCode)) return true;
  if (languageCode.includes('-')) {
    const base = languageCode.split('-', 1)[0];
    if (base && provider.supportedLanguages.includes(base)) return true;
  }
  return false;
}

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

function ProviderBlock({
  provider,
  localSettings,
  update,
}: {
  provider: TtsProviderInfo;
  localSettings: SettingsType;
  update: (patch: Partial<SettingsType>) => void;
}) {
  const providerId = provider.id;
  const providerConfig = localSettings.ttsProviderConfig ?? {};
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
              providerId === 'kurdishtts'
                ? 'kurdishtts.com API key'
                : providerId === 'google'
                  ? 'Google Cloud API key'
                  : 'OpenAI API key'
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
        onChange={(next) =>
          update({ ttsProviderConfig: { ...providerConfig, [providerId]: next } })
        }
      />
    </div>
  );
}

function TtsSection({
  localSettings,
  setLocalSettings,
  setHasChanges,
  dirty,
}: {
  localSettings: SettingsType;
  setLocalSettings: (updater: (prev: SettingsType) => SettingsType) => void;
  setHasChanges: (changed: boolean) => void;
  dirty: boolean;
}) {
  const ttsEnabled = localSettings.ttsEnabled;
  const [previewCode, setPreviewCode] = useState('');

  // Provider registry from the server. Cached forever: it's static metadata.
  const { data: providersResp } = useQuery({
    queryKey: ['tts', 'providers'],
    queryFn: ttsApi.getProviders,
    staleTime: Infinity,
    enabled: ttsEnabled,
  });
  const providers = providersResp?.providers ?? [];

  const update = (patch: Partial<SettingsType>) => {
    setLocalSettings((prev) => ({ ...prev, ...patch }));
    setHasChanges(true);
  };

  // Languages the user actually uses: those with a deck mapping, else the global target.
  const deckLangs = localSettings.deckLanguages ?? {};
  const deckCodes = Object.values(deckLangs).filter(Boolean);
  const usedLangCodes = Array.from(
    new Set(deckCodes.length > 0 ? deckCodes : [localSettings.targetLanguage].filter(Boolean))
  );
  const { data: languages } = useLanguages();
  const langLabel = (code: string) => {
    const l = languages?.find((x) => x.code === code);
    return l ? `${l.name} (${code})` : code;
  };

  // What the server will actually do (its own provider resolution). It reflects the last
  // SAVED settings, so it is flagged as stale while there are unsaved changes.
  const effective = localSettings._ttsEffective ?? {};
  const overrides = localSettings.ttsProviderByLanguage ?? {};
  const voicesByProvider = localSettings.ttsVoicesByProviderLanguage ?? {};
  const defaultId = localSettings.ttsDefaultProvider ?? '';
  const defaultProvider = providers.find((p) => p.id === defaultId);
  const hasOpenRouterKey = Boolean(localSettings.openRouterApiKey);

  // Voice preview language: a used language that has a sample sentence.
  const previewable = usedLangCodes.filter((c) => effective[c]?.sample);
  const activePreview = previewable.includes(previewCode) ? previewCode : previewable[0];
  const previewSample = activePreview ? (effective[activePreview]?.sample ?? null) : null;

  const setVoices = (providerId: TtsProviderId, key: string, voices: string[]) => {
    const nextProvider: Record<string, string[]> = { ...(voicesByProvider[providerId] ?? {}) };
    if (voices.length > 0) nextProvider[key] = voices;
    else delete nextProvider[key];
    const next = { ...voicesByProvider, [providerId]: nextProvider };
    if (Object.keys(nextProvider).length === 0) delete next[providerId];
    update({ ttsVoicesByProviderLanguage: next });
  };

  const overrideCount = Object.keys(overrides).length;
  const overrideProviderIds = Array.from(new Set(Object.values(overrides))).filter(
    (id) => id !== defaultId
  );

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <div>
          <Label>Spoken audio</Label>
          <p className="text-xs text-muted-foreground">
            Real voices for new cards (saved in Anki) and the speaker buttons. Audio is only made
            when you add a card or press a speaker button.
          </p>
        </div>
        <input
          type="checkbox"
          checked={ttsEnabled}
          onChange={(e: ChangeEvent<HTMLInputElement>) => update({ ttsEnabled: e.target.checked })}
          className="h-4 w-4 rounded border-input"
        />
      </div>

      {!ttsEnabled ? null : (
        <>
          {/* 1. What will actually happen, per language, from the server's own resolution */}
          <div className="rounded-md border border-border p-2 space-y-1">
            <p className="text-xs font-medium">What will play</p>
            {usedLangCodes.length === 0 && (
              <p className="text-xs text-muted-foreground">
                Pick a language for a deck first (Anki tab).
              </p>
            )}
            {usedLangCodes.map((code) => {
              const e = effective[code];
              const missing = !e?.provider;
              return (
                <p
                  key={code}
                  className={`text-xs flex items-start gap-1.5 ${
                    missing ? 'text-yellow-700 dark:text-yellow-400' : ''
                  }`}
                >
                  {missing ? (
                    <AlertTriangle className="h-3.5 w-3.5 mt-px shrink-0" />
                  ) : (
                    <CheckCircle className="h-3.5 w-3.5 mt-px shrink-0 text-green-600" />
                  )}
                  <span>
                    {langLabel(code)}:{' '}
                    {missing
                      ? `browser voice only (no provider)${
                          defaultId === 'openrouter' && !hasOpenRouterKey
                            ? ': add your OpenRouter key above'
                            : ''
                        }`
                      : `${e?.providerName ?? e?.provider}${
                          e && e.voiceCount > 0
                            ? ` · ${e.voiceCount} voice${e.voiceCount === 1 ? '' : 's'}`
                            : ' · default voice'
                        }${e?.source === 'language' ? ' (language override)' : ''}`}
                  </span>
                </p>
              );
            })}
            {dirty && (
              <p className="text-xs text-muted-foreground">
                Unsaved changes: press Save to update this list.
              </p>
            )}
          </div>

          {/* 2. Default provider: the common case needs nothing else */}
          <div className="space-y-1">
            <Label htmlFor="tts-default-provider">Default provider</Label>
            <Select
              id="tts-default-provider"
              value={defaultId}
              onChange={(e: ChangeEvent<HTMLSelectElement>) =>
                update({ ttsDefaultProvider: e.target.value as TtsProviderId | '' })
              }
            >
              <option value="">None (browser voice only)</option>
              {providers
                .filter((p) => p.available)
                .map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.displayName}
                  </option>
                ))}
            </Select>
            <p className="text-xs text-muted-foreground">
              Used for every language that doesn&apos;t have its own provider below.
            </p>
          </div>

          {/* 3. Model, key and test for the default provider */}
          {defaultProvider && (
            <div className="border-l-2 border-border pl-3 py-1">
              <ProviderBlock
                provider={defaultProvider}
                localSettings={localSettings}
                update={update}
              />
            </div>
          )}

          {/* 4. Voices (OpenRouter voices are multilingual, so one list serves every language) */}
          {defaultId === 'openrouter' && (
            <div className="space-y-1">
              <div className="flex items-center justify-between gap-2">
                <Label>Voices</Label>
                {previewable.length > 1 && (
                  <Select
                    value={activePreview ?? ''}
                    onChange={(e: ChangeEvent<HTMLSelectElement>) => setPreviewCode(e.target.value)}
                    className="w-[12rem]"
                    aria-label="Language to preview voices in"
                  >
                    {previewable.map((c) => (
                      <option key={c} value={c}>
                        Preview in {langLabel(c)}
                      </option>
                    ))}
                  </Select>
                )}
              </div>
              <VoicePicker
                providerId="openrouter"
                locale="*"
                selected={voicesByProvider.openrouter?.['*'] ?? []}
                onChange={(v) => setVoices('openrouter', '*', v)}
                previewLanguage={activePreview}
                previewSample={previewSample}
              />
              <p className="text-xs text-muted-foreground">
                Pick several to rotate between them, one per card. The play buttons say a short
                sample sentence with the saved model
                {dirty ? ' (save first to hear model changes)' : ''}; each voice costs a fraction of
                a cent once, then is reused.
              </p>
            </div>
          )}

          {/* 5. Per-language overrides, collapsed */}
          <details className="rounded-md border border-border">
            <summary className="cursor-pointer px-2 py-1.5 text-sm">
              Use a different provider for one language
              {overrideCount > 0 ? ` (${overrideCount} set)` : ''}
            </summary>
            <div className="p-2 space-y-3">
              {usedLangCodes.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  Pick a language for a deck first (Anki tab).
                </p>
              ) : (
                usedLangCodes.map((code) => {
                  const compatible = providers.filter(
                    (p) => p.available && providerSupports(p, code)
                  );
                  const current = overrides[code] ?? '';
                  const picked = current ? providers.find((p) => p.id === current) : null;
                  const locale = effective[code]?.locale ?? code;
                  const voicesForLang =
                    (voicesByProvider[current as TtsProviderId] ?? {})[locale] ?? [];
                  return (
                    <div key={code} className="space-y-1">
                      <div className="flex items-center gap-2">
                        <span className="text-sm flex-1 truncate">{langLabel(code)}</span>
                        <Select
                          value={current}
                          onChange={(e: ChangeEvent<HTMLSelectElement>) => {
                            const v = e.target.value as TtsProviderId | '';
                            const next: Record<string, TtsProviderId> = { ...overrides };
                            if (v) next[code] = v;
                            else delete next[code];
                            update({ ttsProviderByLanguage: next });
                          }}
                          className="w-[14rem]"
                        >
                          <option value="">Use the default</option>
                          {compatible.map((p) => (
                            <option key={p.id} value={p.id}>
                              {p.displayName}
                            </option>
                          ))}
                        </Select>
                      </div>
                      {picked && (
                        <div className="ml-4">
                          <VoicePicker
                            providerId={picked.id as TtsProviderId}
                            locale={locale}
                            selected={voicesForLang}
                            onChange={(voices) =>
                              setVoices(picked.id as TtsProviderId, locale, voices)
                            }
                            previewLanguage={code}
                            previewSample={effective[code]?.sample ?? null}
                          />
                        </div>
                      )}
                    </div>
                  );
                })
              )}
              {overrideProviderIds.map((id) => {
                const p = providers.find((x) => x.id === id);
                return p ? (
                  <div key={id} className="border-l-2 border-border pl-3 py-1">
                    <ProviderBlock provider={p} localSettings={localSettings} update={update} />
                  </div>
                ) : null;
              })}
            </div>
          </details>
        </>
      )}
    </div>
  );
}

const TABS: { id: SettingsTab; label: string }[] = [
  { id: 'ai', label: 'AI' },
  { id: 'anki', label: 'Anki' },
  { id: 'preferences', label: 'Preferences' },
  { id: 'debug', label: 'Debug' },
];

function DebugSection() {
  const { updateSettings } = useSettingsStore();

  const resetOnboarding = async () => {
    await settingsApi.update({ onboardingComplete: false });
    window.location.reload();
  };

  const clearChatHistory = () => {
    localStorage.removeItem(CHAT_STORAGE_KEY);
    window.location.reload();
  };

  const clearDeckLanguages = () => {
    void updateSettings({ deckLanguages: {} });
  };

  const clearAllLocalData = () => {
    if (
      !window.confirm(
        'Clear all local app data (onboarding, chat history, theme)? Settings stored on the server are kept.'
      )
    ) {
      return;
    }
    const keys = Object.keys(localStorage).filter(
      (k) => k.startsWith('anki-defs-') || k === CHAT_STORAGE_KEY
    );
    for (const k of keys) localStorage.removeItem(k);
    window.location.reload();
  };

  return (
    <>
      <div className="space-y-1">
        <p className="text-xs text-muted-foreground">
          Tools for re-testing the new-user flow. These only affect this browser&apos;s local
          storage and the per-deck language mapping — your API keys and other server-side settings
          are untouched.
        </p>
      </div>

      <div className="space-y-3">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-sm font-medium">Reset onboarding</p>
            <p className="text-xs text-muted-foreground">
              Clears the onboarded marker and reloads so the first-run wizard shows again.
            </p>
          </div>
          <Button size="sm" variant="outline" onClick={resetOnboarding}>
            Reset
          </Button>
        </div>

        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-sm font-medium">Clear chat history</p>
            <p className="text-xs text-muted-foreground">
              Removes locally stored chat messages and drafts.
            </p>
          </div>
          <Button size="sm" variant="outline" onClick={clearChatHistory}>
            Clear
          </Button>
        </div>

        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-sm font-medium">Forget deck languages</p>
            <p className="text-xs text-muted-foreground">
              Empties the per-deck language mapping so you&apos;ll be re-prompted the next time you
              pick a deck.
            </p>
          </div>
          <Button size="sm" variant="outline" onClick={clearDeckLanguages}>
            Clear
          </Button>
        </div>

        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-sm font-medium">Clear all local data</p>
            <p className="text-xs text-muted-foreground">
              Onboarding marker, chat history, theme preference. Server-stored settings are kept.
            </p>
          </div>
          <Button size="sm" variant="destructive" onClick={clearAllLocalData}>
            Clear
          </Button>
        </div>
      </div>
    </>
  );
}

// Registry-driven model picker. A stored id that is not in the registry stays
// selectable (so it isn't silently replaced) with a note that cost may be unpriced.
// The detail row always occupies a line so changing selection never shifts layout.
function ModelPicker({
  id,
  label,
  capability,
  value,
  onChange,
}: {
  id: string;
  label: string;
  capability: ModelCapability;
  value: string;
  onChange: (value: string) => void;
}) {
  const selected = findModel(value);
  const custom = isCustomModel(value);
  return (
    <div className="space-y-2">
      <Label htmlFor={id}>{label}</Label>
      <Select
        id={id}
        value={value}
        onChange={(e: ChangeEvent<HTMLSelectElement>) => onChange(e.target.value)}
      >
        {custom && <option value={value}>{value} (custom)</option>}
        {modelsWithCapability(capability).map((m) => (
          <option key={m.id} value={m.id}>
            {modelOptionText(m)}
          </option>
        ))}
      </Select>
      <div className="flex min-h-6 flex-wrap items-center gap-1">
        {custom ? (
          <p className="text-xs text-muted-foreground">
            Custom model id — its cost may display as unpriced.
          </p>
        ) : (
          selected?.capabilities.map((c) => (
            <Badge key={c} variant="outline" className="px-1.5 py-0 font-normal">
              {c}
            </Badge>
          ))
        )}
      </div>
    </div>
  );
}

export function Settings() {
  const queryClient = useQueryClient();
  const { settings, loadSettings } = useSettingsStore();
  const [localSettings, setLocalSettings] = useState<SettingsType>(settings);
  const [hasChanges, setHasChanges] = useState(false);
  const [keyringAvailable, setKeyringAvailable] = useState(true);
  const [showInsecureWarning, setShowInsecureWarning] = useState(false);
  const [activeTab, setActiveTab] = useState<SettingsTab>('anki');

  const { data: serverSettings, isLoading } = useQuery({
    queryKey: ['settings'],
    queryFn: settingsApi.get,
  });

  const updateMutation = useMutation({
    mutationFn: settingsApi.update,
    onSuccess: (data) => {
      if ('_keyringAvailable' in data) {
        setKeyringAvailable(data._keyringAvailable as boolean);
      }
      loadSettings(data);
      setLocalSettings((prev) => ({
        ...data,
        openRouterApiKey: prev.openRouterApiKey,
      }));
      setHasChanges(false);
      setShowInsecureWarning(false);
      queryClient.invalidateQueries({ queryKey: ['settings'] });
    },
    onError: (error) => {
      if (error.message.includes('plain text') || error.message.includes('insecure')) {
        setShowInsecureWarning(true);
      }
    },
  });

  const { data: decks } = useDecks();
  const { data: languages } = useLanguages();

  useEffect(() => {
    if (serverSettings) {
      if ('_keyringAvailable' in serverSettings) {
        setKeyringAvailable(serverSettings._keyringAvailable as boolean);
      }
      loadSettings(serverSettings);
      setLocalSettings(serverSettings);
    }
  }, [serverSettings, loadSettings]);

  const handleChange = (
    key: string,
    value:
      | string
      | boolean
      | string[]
      | Record<string, string>
      | CustomLanguage[]
      | VocabCardTemplates
  ) => {
    setLocalSettings((prev) => ({ ...prev, [key]: value }) as SettingsType);
    setHasChanges(true);
  };

  const handleSave = (insecureConsent = false) => {
    const payload = insecureConsent
      ? { ...localSettings, _insecureStorageConsent: true }
      : localSettings;
    updateMutation.mutate(payload as Partial<SettingsType>);
  };

  const handleReset = () => {
    setLocalSettings(settings);
    setHasChanges(false);
  };

  if (isLoading) {
    return (
      <div className="p-4 flex items-center justify-center">
        <Loader2 className="h-6 w-6 animate-spin" />
      </div>
    );
  }

  return (
    <div className="flex flex-col flex-1 min-h-0">
      {/* Tab bar */}
      <div className="flex border-b border-border flex-shrink-0">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            className={`px-4 py-2.5 text-sm font-medium transition-colors ${
              activeTab === tab.id
                ? 'border-b-2 border-primary text-foreground'
                : 'text-muted-foreground hover:text-foreground'
            }`}
            onClick={() => setActiveTab(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Tab content — scrollable */}
      <div className="p-4 space-y-5 overflow-y-auto flex-1 min-h-0">
        {activeTab === 'ai' && (
          <>
            <div className="space-y-2">
              <Label htmlFor="openrouter-key">OpenRouter API key</Label>
              <Input
                id="openrouter-key"
                type="password"
                value={localSettings.openRouterApiKey}
                onChange={(e: ChangeEvent<HTMLInputElement>) =>
                  handleChange('openRouterApiKey', e.target.value)
                }
                placeholder="sk-or-..."
              />
            </div>
            <ModelPicker
              id="openrouter-model"
              label="Text model"
              capability="text"
              value={localSettings.openRouterModel}
              onChange={(v) => handleChange('openRouterModel', v)}
            />
            <ModelPicker
              id="openrouter-vision-model"
              label="Vision model (photo import)"
              capability="vision"
              value={localSettings.openRouterVisionModel}
              onChange={(v) => handleChange('openRouterVisionModel', v)}
            />

            {!keyringAvailable && (
              <p className="text-xs text-yellow-600 dark:text-yellow-400">
                No system keyring detected — API keys stored in local config file (your user only).
              </p>
            )}

            {/* Embedded TTS audio: paid generation, same OpenRouter key as the models above */}
            <TtsSection
              localSettings={localSettings}
              setLocalSettings={setLocalSettings}
              setHasChanges={setHasChanges}
              dirty={hasChanges}
            />
          </>
        )}

        {activeTab === 'anki' && (
          <>
            <div className="space-y-2">
              <Label htmlFor="default-deck">Default Deck</Label>
              <Select
                id="default-deck"
                value={localSettings.defaultDeck}
                onChange={(e: ChangeEvent<HTMLSelectElement>) =>
                  handleChange('defaultDeck', e.target.value)
                }
                disabled={!decks || decks.length === 0}
              >
                {decks?.map((deck) => (
                  <option key={deck} value={deck}>
                    {deck}
                  </option>
                )) ?? <option>No decks available</option>}
              </Select>
            </div>

            {/* Default Language */}
            <LanguageSection
              localSettings={localSettings}
              languages={languages}
              decks={decks}
              handleChange={handleChange}
            />

            {/* Default Card Types */}
            <div className="space-y-2">
              <Label>Default Card Types</Label>
              <div className="flex gap-4">
                {(['vocab', 'cloze', 'mcCloze'] as CardType[]).map((type) => (
                  <label key={type} className="flex items-center gap-1.5 text-sm cursor-pointer">
                    <input
                      type="checkbox"
                      checked={localSettings.defaultCardTypes.includes(type)}
                      onChange={() => {
                        const types = localSettings.defaultCardTypes.includes(type)
                          ? localSettings.defaultCardTypes.filter((t) => t !== type)
                          : [...localSettings.defaultCardTypes, type];
                        handleChange('defaultCardTypes', types);
                      }}
                      className="h-3.5 w-3.5"
                    />
                    {type === 'vocab' ? 'Vocab' : type === 'cloze' ? 'Cloze' : 'MC Cloze'}
                  </label>
                ))}
              </div>
            </div>

            {/* Vocab Card Templates */}
            <div className="space-y-2">
              <Label>Vocab card templates</Label>
              <div className="flex flex-col gap-1.5">
                {(
                  [
                    {
                      key: 'recognition',
                      label: 'Recognition',
                      hint: 'see word in target language → recall meaning',
                    },
                    {
                      key: 'production',
                      label: 'Production',
                      hint: 'see English → recall target language',
                    },
                    {
                      key: 'listening',
                      label: 'Listening',
                      hint: 'hear word → recall meaning + spelling',
                    },
                  ] as { key: keyof VocabCardTemplates; label: string; hint: string }[]
                ).map(({ key, label, hint }) => (
                  <label key={key} className="flex items-start gap-2 text-sm cursor-pointer">
                    <input
                      type="checkbox"
                      checked={localSettings.vocabCardTemplates[key]}
                      onChange={() =>
                        handleChange('vocabCardTemplates', {
                          ...localSettings.vocabCardTemplates,
                          [key]: !localSettings.vocabCardTemplates[key],
                        })
                      }
                      className="h-3.5 w-3.5 mt-0.5"
                    />
                    <span className="flex-1">
                      <span className="font-medium">{label}</span>
                      <span className="text-muted-foreground"> — {hint}</span>
                    </span>
                  </label>
                ))}
              </div>
              <p className="text-xs text-muted-foreground">
                These are the defaults applied when adding new cards. You can override them per-card
                before adding. Note types are auto-created in Anki on first use.
              </p>
            </div>

            {/* Note Type Health */}
            <NoteTypeRepairButton />
          </>
        )}

        {activeTab === 'preferences' && (
          <>
            <ThemeSelector />

            <div className="flex items-center justify-between">
              <Label htmlFor="transliteration">Show transliteration</Label>
              <input
                id="transliteration"
                type="checkbox"
                checked={localSettings.showTransliteration}
                onChange={(e: ChangeEvent<HTMLInputElement>) =>
                  handleChange('showTransliteration', e.target.checked)
                }
                className="h-4 w-4 rounded border-input"
              />
            </div>

            <div className="flex items-center justify-between">
              <Label htmlFor="left-handed">Left-handed mode</Label>
              <input
                id="left-handed"
                type="checkbox"
                checked={localSettings.leftHanded}
                onChange={(e: ChangeEvent<HTMLInputElement>) =>
                  handleChange('leftHanded', e.target.checked)
                }
                className="h-4 w-4 rounded border-input"
              />
            </div>

            <div className="flex items-center justify-between">
              <Label htmlFor="auto-detect-english">Auto-detect English input</Label>
              <input
                id="auto-detect-english"
                type="checkbox"
                checked={localSettings.autoDetectEnglish}
                onChange={(e: ChangeEvent<HTMLInputElement>) =>
                  handleChange('autoDetectEnglish', e.target.checked)
                }
                className="h-4 w-4 rounded border-input"
              />
            </div>

            <div className="flex items-start justify-between gap-3">
              <div className="space-y-0.5">
                <Label htmlFor="ai-deck-lemmatization">AI-lemmatize deck (comprehensibility)</Label>
                <p className="text-xs text-muted-foreground">
                  Off: matches passage words against your deck as-is. On: spends AI to lemmatize
                  deck headwords once — only helps decks that store inflected forms. Leave off if
                  your cards already use dictionary forms.
                </p>
              </div>
              <input
                id="ai-deck-lemmatization"
                type="checkbox"
                checked={localSettings.aiDeckLemmatization}
                onChange={(e: ChangeEvent<HTMLInputElement>) =>
                  handleChange('aiDeckLemmatization', e.target.checked)
                }
                className="mt-1 h-4 w-4 shrink-0 rounded border-input"
              />
            </div>

            <div className="space-y-2">
              <Label htmlFor="en-bn-prefix">Translation prefix</Label>
              <Input
                id="en-bn-prefix"
                value={localSettings.translationPrefix}
                onChange={(e: ChangeEvent<HTMLInputElement>) =>
                  handleChange('translationPrefix', e.target.value)
                }
                placeholder="bn:"
                className="w-24"
              />
            </div>

            {/* TTS Voice */}
            {hasTTS() && <TtsVoicePicker />}

            <ApiTokenSection />
          </>
        )}

        {activeTab === 'debug' && <DebugSection />}
      </div>

      {/* Sticky footer — always visible */}
      <div className="border-t border-border p-4 flex-shrink-0 space-y-3">
        {showInsecureWarning && (
          <KeyringWarning
            onConfirm={() => handleSave(true)}
            onCancel={() => setShowInsecureWarning(false)}
            saving={updateMutation.isPending}
          />
        )}

        {!showInsecureWarning && (
          <div className="flex gap-2">
            <Button onClick={() => handleSave()} disabled={!hasChanges || updateMutation.isPending}>
              {updateMutation.isPending ? (
                <>
                  <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                  Saving...
                </>
              ) : (
                'Save Changes'
              )}
            </Button>
            <Button variant="outline" onClick={handleReset} disabled={!hasChanges}>
              Discard changes
            </Button>
          </div>
        )}

        {updateMutation.isError && !showInsecureWarning && (
          <p className="text-sm text-destructive">Failed to save settings. Please try again.</p>
        )}
      </div>
    </div>
  );
}
