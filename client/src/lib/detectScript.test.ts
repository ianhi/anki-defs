import { describe, it, expect } from 'vitest';
import { detectScript, checkScriptMismatch } from './detectScript';

describe('detectScript', () => {
  it('detects bengali script for Bangla text', () => {
    expect(detectScript('আমি বই পড়ি। তুমি কী করো?')).toBe('bengali');
  });

  it('detects tamil script', () => {
    expect(detectScript('நான் தமிழ் கற்கிறேன்.')).toBe('tamil');
  });

  it('detects latin script for Spanish', () => {
    expect(detectScript('Hola, ¿cómo estás? Estoy bien.')).toBe('latin');
  });

  it('detects latin script for English', () => {
    expect(detectScript('The quick brown fox jumps over the lazy dog.')).toBe('latin');
  });

  it('detects devanagari for Hindi', () => {
    expect(detectScript('मैं किताब पढ़ रहा हूँ।')).toBe('devanagari');
  });

  it('returns unknown for very short or non-letter input', () => {
    expect(detectScript('')).toBe('unknown');
    expect(detectScript('1234')).toBe('unknown');
    expect(detectScript('।।।')).toBe('unknown');
  });

  it('handles mixed scripts by majority', () => {
    expect(detectScript('আমি Python ভাষা শিখছি বাড়িতে বসে।')).toBe('bengali');
  });
});

describe('checkScriptMismatch', () => {
  it('returns null when scripts match', () => {
    expect(checkScriptMismatch('আমি বই পড়ি।', 'bengali', 'Bangla')).toBe(null);
    expect(checkScriptMismatch('Hola mundo, como estas?', 'latin', 'Spanish')).toBe(null);
  });

  it('warns when Latin text is pasted into a Bengali-script deck', () => {
    const result = checkScriptMismatch(
      'The quick brown fox jumps over the lazy dog.',
      'bengali',
      'Bangla'
    );
    expect(result).not.toBe(null);
    expect(result?.detected).toBe('latin');
    expect(result?.expected).toBe('bengali');
    expect(result?.message).toContain('Bangla');
  });

  it('warns when Bangla text is pasted into a Latin-script deck', () => {
    const result = checkScriptMismatch('আমি ভাত খাই। তুমি কী করো?', 'latin', 'Spanish');
    expect(result?.detected).toBe('bengali');
    expect(result?.expected).toBe('latin');
  });

  it('does not warn when text is too short to judge', () => {
    expect(checkScriptMismatch('hi', 'bengali', 'Bangla')).toBe(null);
  });

  it('does not warn when expected script is undefined', () => {
    expect(checkScriptMismatch('আমি বই পড়ি।', undefined, 'Custom')).toBe(null);
  });
});
