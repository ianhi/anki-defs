import { MODEL_REGISTRY, type ModelCapability, type ModelInfo } from 'shared';

/** Compact price label: "Free", "$0.10/$0.40 per M", or "unpriced". */
export function priceLabel(m: ModelInfo): string {
  if (!m.pricing) return 'unpriced';
  if (m.pricing.input === 0 && m.pricing.output === 0) return 'Free';
  return `$${m.pricing.input.toFixed(2)}/$${m.pricing.output.toFixed(2)} per M`;
}

/** Option text shown in model pickers: name plus price. */
export function modelOptionText(m: ModelInfo): string {
  return `${m.name} · ${priceLabel(m)}`;
}

/** Registry models offering a capability (the vision picker lists only `vision`). */
export function modelsWithCapability(capability: ModelCapability): ModelInfo[] {
  return MODEL_REGISTRY.filter((m) => m.capabilities.includes(capability));
}

export function findModel(id: string): ModelInfo | undefined {
  return MODEL_REGISTRY.find((m) => m.id === id);
}

/** True for a stored model id that is not in the registry (user-supplied/custom). */
export function isCustomModel(id: string | undefined): boolean {
  return !!id && !findModel(id);
}
