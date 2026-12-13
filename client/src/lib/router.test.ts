import { describe, it, expect } from 'vitest';
import { normalizePath, parentOf } from './router';

describe("the open Text's add/edit screens", () => {
  it('go back to the reading, not the library', () => {
    expect(parentOf('/reader/read/paste')).toBe('/reader/read');
    expect(parentOf('/reader/read/photo')).toBe('/reader/read');
  });

  it('reopen as the reading after a reload (their target lives in memory)', () => {
    expect(normalizePath('/reader/read/paste')).toBe('/reader/read');
    expect(normalizePath('/reader/read/photo')).toBe('/reader/read');
  });
});
