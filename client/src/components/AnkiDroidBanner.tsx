import { useAnkiStatus, usePlatform } from '@/hooks/useAnki';
import { AlertBanner } from './AlertBanner';
import { OpenAndroidSettingsButton } from './OpenAndroidSettingsButton';

/**
 * Android only: shown while Defs cannot reach AnkiDroid. After two refusals Android stops showing
 * its permission dialog, so the way back is the app's settings screen, one tap away here.
 */
export function AnkiDroidBanner() {
  const platform = usePlatform();
  const { data: connected } = useAnkiStatus();
  if (platform !== 'android' || connected !== false) return null;
  return (
    <AlertBanner tone="warning" title="Defs can't reach AnkiDroid">
      <p className="opacity-90">
        Install AnkiDroid, or allow Defs to use it: in Android settings, open Permissions and allow
        the AnkiDroid database. Cards will be queued until then.
      </p>
      <OpenAndroidSettingsButton />
    </AlertBanner>
  );
}
