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
import { Select } from '../ui/Select';

/** One studied language: name, its decks, locale, and audio. */
export function LanguageCard({
  entry,
  index,
  settings,
  files,
  decks,
  onDeckChange,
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
  decks: string[] | undefined;
  onDeckChange: (key: 'chatDeck' | 'readerDeck', deck: string) => void;
  providers: TtsProviderInfo[] | undefined;
  dirty: boolean;
  onChange: (next: LanguageEntry) => void;
  onMoveUp: () => void;
  onRemove: () => void;
}) {
  const mappedDecks = Object.entries(settings.deckLanguages)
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
            {index === 0 ? ' · first (used when none is selected)' : ''}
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

      <DeckSelect
        id={`lang-chat-${entry.code}`}
        label="Chat deck"
        value={entry.chatDeck ?? ''}
        decks={decks}
        emptyLabel="None"
        onChange={(deck) => onDeckChange('chatDeck', deck)}
      />
      <DeckSelect
        id={`lang-reader-${entry.code}`}
        label="Reader deck"
        value={entry.readerDeck ?? ''}
        decks={decks}
        emptyLabel="Same as Chat deck"
        onChange={(deck) => onDeckChange('readerDeck', deck)}
      />
      <p className="text-xs text-muted-foreground">
        Decks: {mappedDecks.length > 0 ? mappedDecks.join(', ') : 'none yet'}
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

/** One deck choice of a language; a saved deck Anki no longer lists stays selectable. */
function DeckSelect({
  id,
  label,
  value,
  decks,
  emptyLabel,
  onChange,
}: {
  id: string;
  label: string;
  value: string;
  decks: string[] | undefined;
  emptyLabel: string;
  onChange: (deck: string) => void;
}) {
  const listed = decks ?? [];
  return (
    <div className="space-y-1">
      <Label htmlFor={id}>{label}</Label>
      <Select
        id={id}
        value={value}
        onChange={(e: ChangeEvent<HTMLSelectElement>) => onChange(e.target.value)}
      >
        <option value="">{emptyLabel}</option>
        {value && !listed.includes(value) && <option value={value}>{value}</option>}
        {listed.map((d) => (
          <option key={d} value={d}>
            {d}
          </option>
        ))}
      </Select>
    </div>
  );
}
