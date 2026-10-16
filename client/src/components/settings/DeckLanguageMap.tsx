import { useState, type ChangeEvent } from 'react';
import { X } from 'lucide-react';
import type { LanguageEntry } from 'shared';
import { languageLabel, type LanguageFile } from '@/lib/languages';
import { Button } from '../ui/Button';
import { Label } from '../ui/Label';
import { Select } from '../ui/Select';

function LanguageSelect({
  value,
  entries,
  files,
  onChange,
  disabled,
  className,
  placeholder,
  label,
}: {
  value: string;
  entries: LanguageEntry[];
  files: LanguageFile[] | undefined;
  onChange: (code: string) => void;
  disabled?: boolean;
  className?: string;
  placeholder?: string;
  label: string;
}) {
  const known = entries.some((e) => e.code === value);
  return (
    <Select
      aria-label={label}
      value={value}
      disabled={disabled}
      className={className}
      onChange={(e: ChangeEvent<HTMLSelectElement>) => onChange(e.target.value)}
    >
      {placeholder !== undefined && <option value="">{placeholder}</option>}
      {value && !known && <option value={value}>{languageLabel(value, files, entries)}</option>}
      {entries.map((e) => (
        <option key={e.code} value={e.code}>
          {languageLabel(e.code, files, entries)}
        </option>
      ))}
    </Select>
  );
}

/** deck -> language, choosing only from the "Languages I study" list. */
export function DeckLanguageMap({
  deckLanguages,
  entries,
  files,
  decks,
  onChange,
}: {
  deckLanguages: Record<string, string>;
  entries: LanguageEntry[];
  files: LanguageFile[] | undefined;
  decks: string[] | undefined;
  onChange: (next: Record<string, string>) => void;
}) {
  const [newDeck, setNewDeck] = useState('');
  const available = (decks ?? []).filter((d) => !(d in deckLanguages));

  return (
    <div className="space-y-2">
      <Label>Deck languages</Label>
      <p className="text-xs text-muted-foreground">
        Which language each deck is in. Subdecks inherit their parent&apos;s, so set the top-level
        deck. Languages come from the list above.
      </p>

      {Object.entries(deckLanguages).map(([deck, code]) => (
        <div key={deck} className="flex items-center gap-2">
          <span className="text-sm truncate shrink min-w-0" title={deck}>
            {deck}
          </span>
          <span className="text-muted-foreground text-sm shrink-0">&rarr;</span>
          <LanguageSelect
            label={`Language of ${deck}`}
            value={code}
            entries={entries}
            files={files}
            onChange={(next) => onChange({ ...deckLanguages, [deck]: next })}
            className="flex-1 min-w-0"
          />
          <Button
            variant="ghost"
            size="icon"
            className="h-7 w-7 shrink-0"
            onClick={() => {
              const next = { ...deckLanguages };
              delete next[deck];
              onChange(next);
            }}
            title="Remove deck language"
          >
            <X className="h-3.5 w-3.5" />
          </Button>
        </div>
      ))}

      {/* Both controls are always present so choosing a deck shifts nothing. */}
      <div className="flex items-center gap-2">
        <Select
          aria-label="Deck to map"
          value={newDeck}
          onChange={(e: ChangeEvent<HTMLSelectElement>) => setNewDeck(e.target.value)}
          disabled={available.length === 0}
          className="flex-1 min-w-0"
        >
          <option value="">
            {available.length === 0 ? 'No unmapped decks' : 'Select deck...'}
          </option>
          {available.map((d) => (
            <option key={d} value={d}>
              {d}
            </option>
          ))}
        </Select>
        <span className="text-muted-foreground text-sm shrink-0">&rarr;</span>
        <LanguageSelect
          label="Language for the selected deck"
          value=""
          entries={entries}
          files={files}
          placeholder={entries.length === 0 ? 'Add a language first' : 'Language...'}
          disabled={!newDeck || entries.length === 0}
          onChange={(code) => {
            if (!newDeck || !code) return;
            onChange({ ...deckLanguages, [newDeck]: code });
            setNewDeck('');
          }}
          className="flex-1 min-w-0"
        />
      </div>
    </div>
  );
}
