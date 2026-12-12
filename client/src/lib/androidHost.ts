import androidHost from '../../../shared/data/android-host.json' with { type: 'json' };

// The Android app's WebView host catches a navigation to these paths and acts instead of loading
// them; call these only when the platform is `android`.

/** Opens Android's settings screen for Defs (permissions). */
export function openAndroidAppSettings(): void {
  window.location.assign(androidHost.appSettingsPath);
}

/** Opens Android's text-to-speech settings, where the phone voice for a language is added or chosen. */
export function openAndroidSpeechSettings(): void {
  window.location.assign(androidHost.speechSettingsPath);
}

/**
 * Opens Android's share sheet with a debug report: app and phone versions, the problems the app
 * recorded and its recent log, with keys and tokens removed. Nothing leaves the phone unless the
 * user picks a destination there.
 */
export function shareAndroidDebugReport(): void {
  window.location.assign(androidHost.debugReportPath);
}
