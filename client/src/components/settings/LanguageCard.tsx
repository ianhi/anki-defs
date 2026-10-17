import type { ChangeEvent } from 'react';
import { ChevronUp, X } from 'lucide-react';
import type { LanguageEntry, Settings } from 'shared';
import type { TtsProviderInfo } from '@/lib/api/tts';
import { languageLabel, normalizeLocale, type LanguageFile } from '@/lib/languages';
import { Button } from '../ui/Button';
import { Card } from '../ui/Card';
import { Input } from '../ui/Input';
import { Label } from '../ui/Label';
import { LanguageAudio } from './LanguageAudio';

/** One studied language: name, its decks, locale, and audio. */
export function LanguageCard({
  entry,
  index,
  settings,
  files,
  providers,
  dirty,
  onChange,
  onMoveUp,
  onRemove,
}: {
  entry: LanguageEntry;
  index: number;
  settings: Settings;
  files: LanguageFile[] | undefined;
  providers: TtsProviderInfo[] | undefined;
  dirty: boolean;
  onChange: (next: LanguageEntry) => void;
  onMoveUp: () => void;
  onRemove: () => void;
}) {
  const decks = Object.entries(settings.deckLanguages)
    .filter(([, code]) => code === entry.code)
    .map(([deck]) => deck);
  const localeId = `lang-locale-${entry.code}`;
  const defaultLocale = settings._ttsEffective?.[entry.code]?.locale ?? entry.code;

  return (
    <Card className="p-3 space-y-3">
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium truncate">
            {languageLabel(entry.code, files, settings.languages)}
          </p>
          <p className="text-xs text-muted-foreground truncate">
            {entry.code}
            {entry.custom ? ' · custom (generic prompts)' : ''}
            {index === 0 ? ' · first (fallback when the default deck has no language)' : ''}
          </p>
        </div>
        {index > 0 && (
          <Button
            variant="ghost"
            size="icon"
            className="h-7 w-7 shrink-0"
            onClick={onMoveUp}
            title="Move up"
          >
            <ChevronUp className="h-3.5 w-3.5" />
          </Button>
        )}
        <Button
          variant="ghost"
          size="icon"
          className="h-7 w-7 shrink-0"
          onClick={onRemove}
          title="Remove language"
        >
          <X className="h-3.5 w-3.5" />
        </Button>
      </div>

      <p className="text-xs text-muted-foreground">
        Decks: {decks.length > 0 ? decks.join(', ') : 'none yet (map one below)'}
      </p>

      <div className="space-y-1">
        <Label htmlFor={localeId}>Locale</Label>
        <Input
          id={localeId}
          value={entry.ttsLocale ?? ''}
          onChange={(e: ChangeEvent<HTMLInputElement>) => {
            const locale = normalizeLocale(e.target.value);
            // undefined drops the key on save (JSON), i.e. back to the language default.
            onChange({ ...entry, ttsLocale: locale || undefined });
          }}
          placeholder={`${defaultLocale} (default)`}
        />
        <p className="text-xs text-muted-foreground">
          Used for Anki&apos;s <code>{'{{tts}}'}</code> tag and the voice list. Override only if,
          say, Mexican Spanish should use <code>es-US</code> voices. Applies to newly created cards.
        </p>
      </div>

      <LanguageAudio
        entry={entry}
        settings={settings}
        providers={providers}
        dirty={dirty}
        onChange={(tts) => onChange({ ...entry, tts })}
      />
    </Card>
  );
}
