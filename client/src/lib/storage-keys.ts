export const CHAT_STORAGE_KEY = 'anki-defs-chat';
export const THEME_STORAGE_KEY = 'anki-defs-theme';
export const READER_STORAGE_KEY = 'anki-defs-reader';
/** Which main screen is open: chat, reader or bulk (the mode only). */
export const MAIN_VIEW_STORAGE_KEY = 'anki-defs-main-view';

/** Migrate localStorage keys from old bangla-* names to anki-defs-*. */
export function migrateStorageKeys(): void {
  const migrations: [string, string][] = [['bangla-chat', CHAT_STORAGE_KEY]];
  for (const [oldKey, newKey] of migrations) {
    const value = localStorage.getItem(oldKey);
    if (value !== null && localStorage.getItem(newKey) === null) {
      localStorage.setItem(newKey, value);
      localStorage.removeItem(oldKey);
    }
  }
}
