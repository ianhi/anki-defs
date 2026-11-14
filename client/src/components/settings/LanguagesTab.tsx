import type { LanguageEntry } from 'shared';
import { useDecks, useLanguages } from '@/hooks/useAnki';
import { useTtsProviders } from '@/hooks/useTtsProviders';
import { languageLabel, newLanguageEntry } from '@/lib/languages';
import { AddLanguage } from './AddLanguage';
import { DeckLanguageMap } from './DeckLanguageMap';
import { LanguageCard } from './LanguageCard';
import type { SettingsTabProps } from './types';

/** "Languages I study": the root of locale, audio and deck mapping. */
export function LanguagesTab({ draft, update, dirty }: SettingsTabProps) {
  const { data: files } = useLanguages();
  const { data: decks } = useDecks();
  const providers = useTtsProviders();
  const entries = draft.languages;

  const setEntries = (languages: LanguageEntry[]) => update({ languages });

  // A chosen deck becomes one of the language's decks, so its words count as known.
  const setDeck = (code: string, key: 'chatDeck' | 'readerDeck', deck: string) =>
    update((prev) => ({
      languages: prev.languages.map((e) =>
        e.code === code ? { ...e, [key]: deck || undefined } : e
      ),
      deckLanguages: deck ? { ...prev.deckLanguages, [deck]: code } : prev.deckLanguages,
    }));

  const remove = (entry: LanguageEntry) => {
    const mapped = Object.entries(draft.deckLanguages)
      .filter(([, code]) => code === entry.code)
      .map(([deck]) => deck);
    if (mapped.length > 0) {
      const ok = window.confirm(
        `${languageLabel(entry.code, files, entries)} is used by ${mapped.join(', ')}. ` +
          'Removing it also clears the language of those decks (you will be asked again). Remove it?'
      );
      if (!ok) return;
    }
    const deckLanguages = Object.fromEntries(
      Object.entries(draft.deckLanguages).filter(([, code]) => code !== entry.code)
    );
    update({ languages: entries.filter((e) => e.code !== entry.code), deckLanguages });
  };

  return (
    <>
      <p className="text-xs text-muted-foreground">
        The languages you study. Each has its own decks (where its cards go), locale and
        spoken-audio choice.
      </p>

      {entries.length === 0 && (
        <p className="text-sm text-muted-foreground">No languages yet. Add one below.</p>
      )}

      {entries.map((entry, index) => (
        <LanguageCard
          key={entry.code}
          entry={entry}
          index={index}
          settings={draft}
          files={files}
          decks={decks}
          onDeckChange={(key, deck) => setDeck(entry.code, key, deck)}
          providers={providers}
          dirty={dirty}
          onChange={(next) => setEntries(entries.map((e) => (e.code === entry.code ? next : e)))}
          onMoveUp={() => {
            const next = [...entries];
            [next[index - 1], next[index]] = [next[index]!, next[index - 1]!];
            setEntries(next);
          }}
          onRemove={() => remove(entry)}
        />
      ))}

      <AddLanguage
        files={files}
        entries={entries}
        onAdd={(code) => setEntries([...entries, newLanguageEntry(code, draft.ttsDefaultProvider)])}
        onAddCustom={(code, name) =>
          setEntries([...entries, newLanguageEntry(code, draft.ttsDefaultProvider, { name })])
        }
      />

      <DeckLanguageMap
        deckLanguages={draft.deckLanguages}
        entries={entries}
        files={files}
        decks={decks}
        onChange={(deckLanguages) => update({ deckLanguages })}
      />
    </>
  );
}
