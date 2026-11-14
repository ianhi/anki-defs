/**
 * Pure helpers for the "Languages I study" list (`Settings.languages`) and for
 * saving only what the user changed.
 */
import type { LanguageEntry, Settings } from 'shared';

/** Language file as served by `GET /api/anki/languages`. */
export interface LanguageFile {
  code: string;
  name: string;
  nativeName: string;
}

/** Last-resort primary language (matches the server's fallback). */
const FALLBACK_LANGUAGE = 'bn-IN';

/**
 * The active language: `activeLanguage` (the header's choice) when it is a listed language,
 * else `languages[0]`, else `bn-IN`. Mirrors the server helper.
 */
export function primaryLanguage(settings: Pick<Settings, 'activeLanguage' | 'languages'>): string {
  const codes = settings.languages.map((l) => l.code);
  if (codes.includes(settings.activeLanguage)) return settings.activeLanguage;
  return codes[0] || FALLBACK_LANGUAGE;
}

type DeckSettings = Pick<Settings, 'activeLanguage' | 'languages'>;

/** The deck Chat adds cards to for a language (default: the active one); '' when unset. */
export function chatDeck(settings: DeckSettings, code?: string): string {
  const target = code ?? primaryLanguage(settings);
  return settings.languages.find((l) => l.code === target)?.chatDeck ?? '';
}

/** The deck every Reader card of a language goes to: its Reader deck, else its Chat deck. */
export function readerDeck(settings: DeckSettings, code?: string): string {
  const target = code ?? primaryLanguage(settings);
  const entry = settings.languages.find((l) => l.code === target);
  return entry?.readerDeck || chatDeck(settings, target);
}

/** A new list entry; its provider starts as `ttsDefaultProvider` (null when none). */
export function newLanguageEntry(
  code: string,
  ttsDefaultProvider: Settings['ttsDefaultProvider'],
  custom?: { name: string }
): LanguageEntry {
  return {
    code,
    ...(custom ? { name: custom.name, custom: true } : {}),
    tts: { provider: ttsDefaultProvider || null, voices: [] },
  };
}

/** "Bangla (বাংলা)" for file-backed languages, the entered name for custom ones, else the code. */
export function languageLabel(
  code: string,
  files: LanguageFile[] | undefined,
  entries: LanguageEntry[]
): string {
  const file = files?.find((l) => l.code === code);
  if (file) return file.nativeName ? `${file.name} (${file.nativeName})` : file.name;
  return entries.find((e) => e.code === code)?.name ?? code;
}

/**
 * Three-way merge when fresh server settings arrive while the form is open: keys the user
 * has not edited (draft == baseline) follow the server, edited keys keep the draft, and
 * server-owned `_` fields always follow the server.
 */
export function rebaseDraft(baseline: Settings, draft: Settings, server: Settings): Settings {
  const edited = diffSettings(baseline, draft) as Record<string, unknown>;
  const merged: Record<string, unknown> = { ...server };
  for (const [key, value] of Object.entries(edited)) merged[key] = value;
  return merged as unknown as Settings;
}

/**
 * Locale used for this language's TTS voice lists: the draft override, else the server's
 * (saved) resolution, else the code itself.
 */
export function effectiveLocale(
  entry: LanguageEntry,
  effective: Settings['_ttsEffective']
): string {
  return entry.ttsLocale || effective?.[entry.code]?.locale || entry.code;
}

/** Hyphen form, as the server stores it (`es_US` -> `es-US`). */
export function normalizeLocale(value: string): string {
  return value.trim().replace(/_/g, '-');
}

/**
 * Keys of `draft` whose value differs from `baseline` (deep compare), as a patch.
 * Server-owned `_`-prefixed fields are never part of it. Sending only this keeps a
 * `deckLanguages` write made elsewhere (the header) from being overwritten by a stale draft.
 */
export function diffSettings(baseline: Settings, draft: Settings): Partial<Settings> {
  const patch: Record<string, unknown> = {};
  const base = baseline as unknown as Record<string, unknown>;
  for (const [key, value] of Object.entries(draft)) {
    if (key.startsWith('_')) continue;
    if (JSON.stringify(value) !== JSON.stringify(base[key])) patch[key] = value;
  }
  return patch as Partial<Settings>;
}
