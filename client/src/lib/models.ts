import { create } from 'zustand';
import { MODEL_PRICING, MODEL_REGISTRY, type ModelCapability, type ModelInfo } from 'shared';

type Pricing = { input: number; output: number };

/** Current prices from the server (`hooks/useModelPrices`); empty until the first answer. */
export const usePriceStore = create<{ prices: Record<string, Pricing> }>(() => ({ prices: {} }));

/** USD per million tokens: the server's current price, else the bundled registry's. */
export function pricingFor(modelId: string): Pricing | null {
  return usePriceStore.getState().prices[modelId] ?? MODEL_PRICING[modelId] ?? null;
}

/** Compact price label: "Free", "$0.10/$0.40 per M", or "unpriced". */
function priceLabel(m: ModelInfo): string {
  const pricing = pricingFor(m.id);
  if (!pricing) return 'unpriced';
  if (pricing.input === 0 && pricing.output === 0) return 'Free';
  return `$${pricing.input.toFixed(2)}/$${pricing.output.toFixed(2)} per M`;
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
