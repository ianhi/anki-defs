import { useState } from 'react';
import { RotateCcw } from 'lucide-react';
import type { UsageTotals } from 'shared';
import { formatTotalCost } from '@/lib/utils';

function costLabel(t: UsageTotals): string {
  return formatTotalCost(t.totalCost, t.unpricedCount) ?? '$0';
}

function UsageBlock({ title, totals }: { title: string; totals: UsageTotals }) {
  const tokens = totals.totalInputTokens + totals.totalOutputTokens;
  return (
    <div className="space-y-1">
      <div className="flex justify-between font-medium">
        <span>{title}</span>
        <span>{costLabel(totals)}</span>
      </div>
      <div className="flex justify-between text-muted-foreground">
        <span>Input</span>
        <span>{totals.totalInputTokens.toLocaleString()}</span>
      </div>
      <div className="flex justify-between text-muted-foreground">
        <span>Output</span>
        <span>{totals.totalOutputTokens.toLocaleString()}</span>
      </div>
      <div className="flex justify-between text-muted-foreground">
        <span>Tokens / requests</span>
        <span>
          {tokens.toLocaleString()} / {totals.requestCount.toLocaleString()}
        </span>
      </div>
    </div>
  );
}

/**
 * Header spend. The button shows today's cost (AI + TTS, server's local day); lifetime
 * is in the tooltip and the popover. Fixed width so a changing figure never shifts
 * the header.
 */
export function TokenDisplay({
  today,
  lifetime,
  onReset,
}: {
  today: UsageTotals;
  lifetime: UsageTotals;
  onReset: () => void;
}) {
  const [expanded, setExpanded] = useState(false);

  return (
    <div className="relative mr-1 sm:mr-2 hidden sm:block">
      <button
        className="block w-[9.5rem] text-right whitespace-nowrap text-xs text-muted-foreground tabular-nums hover:text-foreground transition-colors"
        onClick={() => setExpanded(!expanded)}
        title={`Lifetime: ${costLabel(lifetime)}`}
      >
        Today {costLabel(today)}
      </button>
      {expanded && (
        <div className="absolute right-0 top-full mt-1 z-50 bg-popover border border-border rounded-lg shadow-lg p-3 text-xs tabular-nums min-w-[220px]">
          <div className="space-y-3">
            <UsageBlock title="Today" totals={today} />
            <div className="border-t border-border pt-3">
              <UsageBlock title="Lifetime" totals={lifetime} />
            </div>
          </div>
          <button
            className="mt-2.5 w-full flex items-center justify-center gap-1.5 text-muted-foreground hover:text-foreground transition-colors py-1 rounded border border-border hover:bg-muted"
            onClick={(e) => {
              e.stopPropagation();
              onReset();
              setExpanded(false);
            }}
          >
            <RotateCcw className="h-3 w-3" />
            Reset all totals
          </button>
        </div>
      )}
    </div>
  );
}
