import { describe, expect, it } from 'vitest';
import { DEFAULT_SETTINGS } from 'shared';
import type { Settings } from 'shared';
import { diffSettings, newLanguageEntry, primaryLanguage, rebaseDraft } from './languages';

const base = (over: Partial<Settings>): Settings => ({ ...DEFAULT_SETTINGS, ...over });
const entry = (code: string) => newLanguageEntry(code, 'openrouter');

describe('primaryLanguage', () => {
  it('prefers the defaultDeck language (walking ancestors), then languages[0], then bn-IN', () => {
    const s = base({
      defaultDeck: 'Spanish::Verbs',
      deckLanguages: { Spanish: 'es-MX' },
      languages: [entry('ta-IN'), entry('es-MX')],
    });
    expect(primaryLanguage(s)).toBe('es-MX');
    expect(primaryLanguage({ ...s, defaultDeck: 'Other' })).toBe('ta-IN');
    expect(primaryLanguage({ ...s, defaultDeck: 'Other', languages: [] })).toBe('bn-IN');
  });
});

describe('diffSettings', () => {
  it('returns only changed keys and ignores server-owned fields', () => {
    const baseline = base({ deckLanguages: { A: 'bn-IN' }, languages: [entry('bn-IN')] });
    const draft = { ...baseline, leftHanded: true, _ttsEffective: {} };
    expect(diffSettings(baseline, draft)).toEqual({ leftHanded: true });
  });
});

describe('rebaseDraft', () => {
  it('keeps edited keys, takes server changes for untouched ones', () => {
    const baseline = base({ deckLanguages: {}, leftHanded: false });
    const draft = { ...baseline, leftHanded: true };
    const server = { ...baseline, deckLanguages: { A: 'bn-IN' } };
    const merged = rebaseDraft(baseline, draft, server);
    expect(merged.leftHanded).toBe(true);
    expect(merged.deckLanguages).toEqual({ A: 'bn-IN' });
  });
});
