import type { ChangeEvent } from 'react';
import type { CardType, Settings as SettingsType, VocabCardTemplates } from 'shared';
import { useDecks } from '@/hooks/useAnki';
import { Select } from '../ui/Select';
import { Label } from '../ui/Label';
import { NoteTypeRepairButton } from './NoteTypeRepairButton';
import type { SettingsTabProps } from './types';

export function AnkiTab({ draft: localSettings, update }: SettingsTabProps) {
  const { data: decks } = useDecks();
  const handleChange = <K extends keyof SettingsType>(key: K, value: SettingsType[K]) =>
    update({ [key]: value } as Partial<SettingsType>);

  return (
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
  );
}
