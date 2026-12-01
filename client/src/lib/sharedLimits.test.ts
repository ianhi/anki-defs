import { describe, expect, it } from 'vitest';
import { STORY_LENGTHS, STORY_LEVELS } from 'shared';
import limits from '../../../shared/data/limits.json' with { type: 'json' };

// These two stay literal in shared/types.ts because their TypeScript union types need the
// values; the backends validate requests against limits.json, so the lists must match it.
describe('shared literal lists match shared/data/limits.json', () => {
  it('story lengths', () => {
    expect([...STORY_LENGTHS]).toEqual(limits.story.lengths);
  });

  it('story levels', () => {
    expect([...STORY_LEVELS]).toEqual(limits.story.levels);
  });
});
