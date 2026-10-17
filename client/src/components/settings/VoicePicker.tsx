import { useMemo, useState, type ChangeEvent } from 'react';
import { useQuery } from '@tanstack/react-query';
import { X } from 'lucide-react';
import { ttsApi, type TtsVoiceInfo } from '@/lib/api/tts';
import type { TtsProviderId } from 'shared';
import { Input } from '../ui/Input';
import { Badge } from '../ui/Badge';
import { SpeakButton } from '../SpeakButton';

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

/** React Query key for a voice list; shared with the model-change filter in AI & Audio. */
export function ttsVoicesKey(providerId: string, locale: string, model?: string) {
  return ['tts-voices', providerId, locale, model ?? ''] as const;
}

interface VoicePickerProps {
  providerId: TtsProviderId;
  locale: string;
  /**
   * OpenRouter only: the (possibly unsaved) TTS model whose voices to list. Part of the
   * query key, so a model change never shows another model's voices.
   */
  model?: string;
  selected: string[];
  onChange: (voices: string[]) => void;
  /** Language and short sentence for the per-voice preview buttons (click-only, paid, cached). */
  previewLanguage?: string;
  previewSample?: string | null;
}

// Curated 3F+3M pool, mirroring the deck-augment Spanish pipeline. Only
// surfaces when all six are available for the locale.
const CHIRP3_BALANCED_SET = ['Kore', 'Aoede', 'Sulafat', 'Charon', 'Fenrir', 'Orus'];

export function VoicePicker({
  providerId,
  locale,
  model,
  selected,
  onChange,
  previewLanguage,
  previewSample,
}: VoicePickerProps) {
  const [expanded, setExpanded] = useState(false);
  const [showRaw, setShowRaw] = useState(false);
  const { data, isLoading, isError } = useQuery({
    queryKey: ttsVoicesKey(providerId, locale, model),
    queryFn: () => ttsApi.getVoices(providerId, locale, model),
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
        <div className="rounded-md border border-border p-2 space-y-2 min-h-32">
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
