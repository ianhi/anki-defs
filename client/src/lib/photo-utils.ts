import { estimateCostLabel } from '@/lib/models';

export function estimateGenerateCost(n: number, model: string): string | null {
  return estimateCostLabel(model, n * 600, n * 80);
}
