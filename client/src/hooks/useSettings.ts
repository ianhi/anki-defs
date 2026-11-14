import { create } from 'zustand';
import type { Settings } from 'shared';
import { DEFAULT_SETTINGS } from 'shared';
import { settingsApi } from '@/lib/api/settings';
import { createLogger } from '@/lib/logger';

const log = createLogger('Settings');

interface SettingsState {
  settings: Settings;
  isLoaded: boolean;
  /** Select the language Chat and the Reader work in (the header's choice). */
  setActiveLanguage: (code: string) => void;
  loadSettings: (settings: Settings) => void;
  updateSettings: (updates: Partial<Settings>) => Promise<void>;
  fetchSettings: () => Promise<void>;
}

export const useSettingsStore = create<SettingsState>((set) => ({
  settings: DEFAULT_SETTINGS,
  isLoaded: false,

  setActiveLanguage: (code) => {
    set((state) => ({
      settings: { ...state.settings, activeLanguage: code },
    }));
    settingsApi.update({ activeLanguage: code }).catch((err) => {
      log.error('Failed to persist language selection:', err);
    });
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

// Fetch settings from server on startup, and again whenever the tab comes back into view: a
// phone tab left open would otherwise keep settings another device has since changed.
useSettingsStore.getState().fetchSettings();
if (typeof document !== 'undefined') {
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') void useSettingsStore.getState().fetchSettings();
  });
}
