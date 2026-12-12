import settingsFields from '../../../shared/data/settings-fields.json' with { type: 'json' };

const MASK_PREFIX = settingsFields.maskChar.repeat(settingsFields.maskPrefixLength);

/**
 * The last characters of a secret as the server shows a saved one (`shared/data/settings-fields.json`:
 * a run of mask characters, then the end of the key), or null when [value] is not a saved, masked
 * secret (empty, or a key being typed).
 */
export function maskedSecretEnding(value: string | undefined): string | null {
  return value?.startsWith(MASK_PREFIX) ? value.slice(MASK_PREFIX.length) : null;
}
