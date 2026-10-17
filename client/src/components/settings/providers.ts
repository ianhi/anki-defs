import type { TtsProviderInfo } from '@/lib/api/tts';

export function providerSupports(provider: TtsProviderInfo, languageCode: string): boolean {
  if (provider.supportedLanguages === '*') return true;
  if (provider.supportedLanguages.includes(languageCode)) return true;
  if (languageCode.includes('-')) {
    const base = languageCode.split('-', 1)[0];
    if (base && provider.supportedLanguages.includes(base)) return true;
  }
  return false;
}
