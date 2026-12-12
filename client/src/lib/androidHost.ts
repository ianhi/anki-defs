import androidHost from '../../../shared/data/android-host.json' with { type: 'json' };

/**
 * Opens Android's settings screen for Defs (permissions). The Android app's WebView host catches
 * a navigation to this path and never loads it; call only when the platform is `android`.
 */
export function openAndroidAppSettings(): void {
  window.location.assign(androidHost.appSettingsPath);
}
