import { useSettingsStore } from '@/hooks/useSettings';
import { useLanguages } from '@/hooks/useAnki';

/** The current deck and the script its language is written in (for the text-layer check). */
export function useDeckScript(): { deck: string; script: string | undefined } {
  const deck = useSettingsStore((s) => s.settings.defaultDeck);
  const resolveActiveLanguage = useSettingsStore((s) => s.resolveActiveLanguage);
  const { data: languages } = useLanguages();
  const code = resolveActiveLanguage(deck);
  return { deck, script: languages?.find((l) => l.code === code)?.script };
}
