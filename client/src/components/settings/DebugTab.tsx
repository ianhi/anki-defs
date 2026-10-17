import { settingsApi } from '@/lib/api/settings';
import { useSettingsStore } from '@/hooks/useSettings';
import { CHAT_STORAGE_KEY } from '@/lib/storage-keys';
import { Button } from '../ui/Button';

export function DebugTab() {
  const { updateSettings } = useSettingsStore();

  const resetOnboarding = async () => {
    await settingsApi.update({ onboardingComplete: false });
    window.location.reload();
  };

  const clearChatHistory = () => {
    localStorage.removeItem(CHAT_STORAGE_KEY);
    window.location.reload();
  };

  const clearDeckLanguages = () => {
    void updateSettings({ deckLanguages: {} });
  };

  const clearAllLocalData = () => {
    if (
      !window.confirm(
        'Clear all local app data (onboarding, chat history, theme)? Settings stored on the server are kept.'
      )
    ) {
      return;
    }
    const keys = Object.keys(localStorage).filter(
      (k) => k.startsWith('anki-defs-') || k === CHAT_STORAGE_KEY
    );
    for (const k of keys) localStorage.removeItem(k);
    window.location.reload();
  };

  return (
    <>
      <div className="space-y-1">
        <p className="text-xs text-muted-foreground">
          Tools for re-testing the new-user flow. These only affect this browser&apos;s local
          storage and the per-deck language mapping — your API keys and other server-side settings
          are untouched.
        </p>
      </div>

      <div className="space-y-3">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-sm font-medium">Reset onboarding</p>
            <p className="text-xs text-muted-foreground">
              Clears the onboarded marker and reloads so the first-run wizard shows again.
            </p>
          </div>
          <Button size="sm" variant="outline" onClick={resetOnboarding}>
            Reset
          </Button>
        </div>

        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-sm font-medium">Clear chat history</p>
            <p className="text-xs text-muted-foreground">
              Removes locally stored chat messages and drafts.
            </p>
          </div>
          <Button size="sm" variant="outline" onClick={clearChatHistory}>
            Clear
          </Button>
        </div>

        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-sm font-medium">Forget deck languages</p>
            <p className="text-xs text-muted-foreground">
              Empties the per-deck language mapping so you&apos;ll be re-prompted the next time you
              pick a deck.
            </p>
          </div>
          <Button size="sm" variant="outline" onClick={clearDeckLanguages}>
            Clear
          </Button>
        </div>

        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-sm font-medium">Clear all local data</p>
            <p className="text-xs text-muted-foreground">
              Onboarding marker, chat history, theme preference. Server-stored settings are kept.
            </p>
          </div>
          <Button size="sm" variant="destructive" onClick={clearAllLocalData}>
            Clear
          </Button>
        </div>
      </div>
    </>
  );
}
