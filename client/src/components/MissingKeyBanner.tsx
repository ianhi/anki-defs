import { useSettingsStore } from '@/hooks/useSettings';
import { Button } from './ui/Button';
import { AlertBanner } from './AlertBanner';

/**
 * Shown on every device while the server has no OpenRouter API key, so a missing key is
 * visible at once instead of surfacing as a failed lookup. The settings store refetches when
 * the tab comes back into view, so it clears as soon as a key is saved anywhere. First-run
 * setup (onboarding) covers the case before setup is done.
 */
export function MissingKeyBanner({ onOpenSettings }: { onOpenSettings: () => void }) {
  const isLoaded = useSettingsStore((s) => s.isLoaded);
  const hasKey = useSettingsStore((s) => !!s.settings.openRouterApiKey);
  const onboardingComplete = useSettingsStore((s) => !!s.settings.onboardingComplete);
  if (!isLoaded || hasKey || !onboardingComplete) return null;
  return (
    <AlertBanner tone="warning" title="No OpenRouter API key">
      <p className="opacity-90">Definitions, translation, stories and spoken audio need one.</p>
      <Button size="sm" variant="outline" onClick={onOpenSettings}>
        Add it in Settings
      </Button>
    </AlertBanner>
  );
}
