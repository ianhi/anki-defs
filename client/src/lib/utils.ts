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

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

// Convert **word** markdown bold markers to <b>word</b> HTML for Anki
export function markdownBoldToHtml(text: string): string {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts
    .map((part) => {
      const match = part.match(/^\*\*([^*]+)\*\*$/);
      return match?.[1] ? `<b>${escapeHtml(match[1])}</b>` : escapeHtml(part);
    })
    .join('');
}

/**
 * Convert **word** markers to cloze syntax, handling multiple markers.
 * Returns the converted text and the number of cloze deletions created.
 * Display formatting only; the server builds the actual cloze fields
 * (python-server `note_types.cloze_text`).
 */
export function sentenceToCloze(sentence: string, startIndex = 1): { text: string; count: number } {
  let idx = startIndex;
  const text = sentence.replace(/\*\*([^*]+)\*\*/g, (_match, word: string) => {
    return `{{c${idx++}::${word}}}`;
  });
  return { text, count: idx - startIndex };
}

/** Dollar amount with precision that keeps small totals visible. */
export function formatUsd(cost: number): string {
  return `$${cost < 0.01 ? cost.toFixed(4) : cost.toFixed(2)}`;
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
