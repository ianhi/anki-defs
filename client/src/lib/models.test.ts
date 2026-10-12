import { describe, it, expect } from 'vitest';
import { MODEL_REGISTRY } from 'shared';
import { isCustomModel, modelsWithCapability } from './models';

describe('model pickers', () => {
  it('vision list contains only vision-capable models', () => {
    const vision = modelsWithCapability('vision');
    expect(vision.length).toBeGreaterThan(0);
    expect(vision.every((m) => m.capabilities.includes('vision'))).toBe(true);
  });

  it('flags ids outside the registry as custom', () => {
    expect(isCustomModel(MODEL_REGISTRY[0]!.id)).toBe(false);
    expect(isCustomModel('someone/custom-model')).toBe(true);
  });
});
