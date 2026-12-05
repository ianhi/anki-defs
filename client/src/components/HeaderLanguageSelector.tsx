import type { ChangeEvent } from 'react';
import {
  ankiConnectionHint,
  useAnkiStatus,
  useAuthDenied,
  useLanguages,
  usePlatform,
} from '@/hooks/useAnki';
import { useSettingsStore } from '@/hooks/useSettings';
import { primaryLanguage } from '@/lib/languages';
import { AlertCircle, Languages } from 'lucide-react';
import { Select } from './ui/Select';

/**
 * The language Chat and the Reader work in. Which decks its cards go to is set per language
 * in Settings, Languages (Chat deck, Reader deck). Also where a lost Anki connection or a
 * rejected device shows.
 */
export function HeaderLanguageSelector() {
  const entries = useSettingsStore((s) => s.settings.languages);
  const active = useSettingsStore((s) => primaryLanguage(s.settings));
  const setActiveLanguage = useSettingsStore((s) => s.setActiveLanguage);
  const { data: files } = useLanguages();
  const { data: connected } = useAnkiStatus();
  const authDenied = useAuthDenied();
  const platform = usePlatform();

  if (authDenied) {
    return (
      <div
        className="flex items-center gap-2 text-sm text-red-500 font-medium"
        title="The server rejected this device (HTTP 401). See the banner above."
      >
        <AlertCircle className="h-4 w-4" />
        <span className="hidden sm:inline">Not authorized</span>
      </div>
    );
  }

  if (!connected) {
    return (
      <div
        className="flex items-center gap-2 text-sm text-red-500 font-medium"
        title={`${ankiConnectionHint(platform)} Cards will be queued and synced when Anki is available.`}
      >
        <AlertCircle className="h-4 w-4" />
        <span className="hidden sm:inline">Anki not connected</span>
      </div>
    );
  }

  if (entries.length === 0) return null;

  const nameOf = (code: string) =>
    files?.find((l) => l.code === code)?.name ?? entries.find((l) => l.code === code)?.name ?? code;

  return (
    <div className="flex items-center gap-2 min-w-0">
      <Languages className="h-4 w-4 text-muted-foreground hidden sm:block flex-shrink-0" />
      <Select
        aria-label="Language"
        value={active}
        onChange={(e: ChangeEvent<HTMLSelectElement>) => setActiveLanguage(e.target.value)}
        className="h-auto min-w-0 w-auto py-1 sm:py-1.5 font-medium bg-secondary text-secondary-foreground"
      >
        {entries.map((e) => (
          <option key={e.code} value={e.code}>
            {nameOf(e.code)}
          </option>
        ))}
      </Select>
    </div>
  );
}
