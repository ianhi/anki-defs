import { create } from 'zustand';
import type { Settings } from 'shared';
import { DEFAULT_SETTINGS } from 'shared';
import { settingsApi } from '@/lib/api';
import { createLogger } from '@/lib/logger';

const log = createLogger('Settings');

interface SettingsState {
  settings: Settings;
  isLoaded: boolean;
  setDefaultDeck: (deck: string) => void;
  setDeckLanguage: (deck: string, languageCode: string) => void;
  resolveDeckLanguage: (deck: string) => string | undefined;
  /**
   * Full resolution chain used by anything that needs "the language for
   * this deck right now": per-deck mapping (walks `::` ancestors), then
   * the global `targetLanguage` as a final fallback. Prefer this over
   * raw `resolveDeckLanguage` unless you specifically need to know
   * whether the deck has an explicit override (e.g. the language picker).
   */
  resolveActiveLanguage: (deck: string) => string;
  loadSettings: (settings: Settings) => void;
  updateSettings: (updates: Partial<Settings>) => Promise<void>;
  fetchSettings: () => Promise<void>;
}

export const useSettingsStore = create<SettingsState>((set, get) => ({
  settings: DEFAULT_SETTINGS,
  isLoaded: false,

  setDefaultDeck: (deck) => {
    set((state) => ({
      settings: { ...state.settings, defaultDeck: deck },
    }));
    settingsApi.update({ defaultDeck: deck }).catch((err) => {
      log.error('Failed to persist deck selection:', err);
    });
  },

  setDeckLanguage: (deck, languageCode) => {
    const prev = get().settings.deckLanguages;
    if (prev[deck] === languageCode) return;
    const next = { ...prev, [deck]: languageCode };
    set((state) => ({
      settings: { ...state.settings, deckLanguages: next },
    }));
    settingsApi.update({ deckLanguages: next }).catch((err) => {
      log.error('Failed to persist deck language:', err);
    });
  },

  resolveDeckLanguage: (deck) => {
    const deckLangs = get().settings.deckLanguages;
    const parts = deck.split('::');
    while (parts.length > 0) {
      const name = parts.join('::');
      if (deckLangs[name]) return deckLangs[name];
      parts.pop();
    }
    return undefined;
  },

  resolveActiveLanguage: (deck) => {
    return get().resolveDeckLanguage(deck) ?? get().settings.targetLanguage;
  },

  loadSettings: (settings) =>
    set({
      settings,
      isLoaded: true,
    }),

  updateSettings: async (updates) => {
    set((state) => ({
      settings: { ...state.settings, ...updates },
    }));
    try {
      await settingsApi.update(updates);
    } catch (error) {
      log.error('Failed to save settings:', error);
    }
  },

  fetchSettings: async () => {
    try {
      const settings = await settingsApi.get();
      set({ settings, isLoaded: true });
    } catch (error) {
      log.error('Failed to fetch settings:', error);
      set({ isLoaded: true });
    }
  },
}));

// Fetch settings from server on startup
useSettingsStore.getState().fetchSettings();
