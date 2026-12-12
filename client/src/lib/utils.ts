import { clsx, type ClassValue } from 'clsx';
import type { TokenUsage } from 'shared';
import { computeCost } from 'shared';
import { twMerge } from 'tailwind-merge';

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function generateId(): string {
  return Math.random().toString(36).substring(2, 15);
}

/** Strip HTML tags to plain text */
export function stripHtml(html: string): string {
  return html.replace(/<[^>]*>/g, '');
}

/** Dollar amount with precision that keeps small totals visible. */
function formatUsd(cost: number): string {
  return `$${cost < 0.01 ? cost.toFixed(4) : cost.toFixed(2)}`;
}

/** An up-front cost estimate: "$0.03", or "<$0.01" for less. */
export function formatEstimate(usd: number): string {
  return usd < 0.01 ? '<$0.01' : `$${usd.toFixed(2)}`;
}

/** True when a call has no known price (never display it as $0). */
export function isUnpriced(usage: TokenUsage): boolean {
  return usage.priced === false || usage.cost === null;
}

/** Per-call cost label: '—' when unpriced, '' when free, else a dollar amount. */
export function formatCost(usage: TokenUsage): string {
  if (isUnpriced(usage)) return '—';
  const cost = computeCost(usage);
  if (cost === 0) return '';
  if (cost < 0.001) return '<$0.001';
  return `$${cost.toFixed(3)}`;
}

/**
 * Aggregate cost label. Unpriced calls are not in `cost`, so say so rather than
 * present a too-low number as exact: "$0.42 + 3 unpriced", or "3 unpriced" alone.
 * Returns null when there is nothing to show.
 */
export function formatTotalCost(cost: number, unpricedCount = 0): string | null {
  const parts: string[] = [];
  if (cost > 0) parts.push(formatUsd(cost));
  if (unpricedCount > 0) parts.push(`${unpricedCount} unpriced`);
  return parts.length ? parts.join(' + ') : null;
}

export function parseTags(s: string): string[] {
  return s
    .split(',')
    .map((t) => t.trim())
    .filter(Boolean);
}

/** The message of a caught value (an Error's message, else its string form). */
export function errorMessage(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

/** "1 page", "3 pages". */
export function plural(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? '' : 's'}`;
}
