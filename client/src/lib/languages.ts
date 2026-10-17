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
export const FALLBACK_LANGUAGE = 'bn-IN';

/** Deck -> language code, walking `::` ancestors. `undefined` when no ancestor is mapped. */
export function resolveDeckLanguage(
  deckLanguages: Record<string, string>,
  deck: string
): string | undefined {
  const parts = deck.split('::');
  while (parts.length > 0) {
    const code = deckLanguages[parts.join('::')];
    if (code) return code;
    parts.pop();
  }
  return undefined;
}

/** Top-level deck (`Bangla::Immersion` -> `Bangla`). Mirrors the server's `get_root_deck`. */
export function rootDeck(deck: string): string {
  const sep = deck.indexOf('::');
  return sep === -1 ? deck : deck.slice(0, sep);
}

/**
 * The primary language (replaces the old `targetLanguage`): the language of
 * `defaultDeck`, else `languages[0]`, else `bn-IN`. Mirrors the server helper.
 */
export function primaryLanguage(
  settings: Pick<Settings, 'defaultDeck' | 'deckLanguages' | 'languages'>
): string {
  return (
    resolveDeckLanguage(settings.deckLanguages, settings.defaultDeck) ??
    settings.languages[0]?.code ??
    FALLBACK_LANGUAGE
  );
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
