import { describe, expect, it } from 'vitest';
import { pendingIndexBuildCalls } from './indexBuild';

describe('pendingIndexBuildCalls', () => {
  it('only prompts for a skipped build above the confirm threshold', () => {
    expect(pendingIndexBuildCalls(undefined)).toBeNull();
    expect(pendingIndexBuildCalls(5)).toBeNull();
    expect(pendingIndexBuildCalls(20)).toBe(20);
  });
});
