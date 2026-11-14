import { cn } from '@/lib/utils';
import type { ComponentType } from 'react';

export interface OptionTile<K extends string> {
  key: K;
  title: string;
  hint: string;
  icon: ComponentType<{ className?: string }>;
}

/**
 * Equal-weight choice tiles for a mode's home screen: a compact two-column grid on a phone
 * (icon + title), one row with the hint from `sm`. Fixed height, so nothing moves.
 */
export function OptionTiles<K extends string>({
  options,
  onSelect,
}: {
  options: ReadonlyArray<OptionTile<K>>;
  onSelect: (key: K) => void;
}) {
  return (
    <div
      className={cn(
        'grid grid-cols-2 gap-2 sm:gap-3',
        options.length === 4 ? 'sm:grid-cols-4' : options.length === 3 ? 'sm:grid-cols-3' : ''
      )}
    >
      {options.map(({ key, title, hint, icon: Icon }) => (
        <button
          key={key}
          type="button"
          onClick={() => onSelect(key)}
          className="flex h-12 items-center gap-2 rounded-md border border-border bg-card px-3 text-left transition-colors hover:bg-muted sm:h-20 sm:flex-col sm:items-start sm:justify-center sm:gap-1"
        >
          <Icon className="h-4 w-4 shrink-0 text-muted-foreground sm:h-5 sm:w-5" />
          <span className="min-w-0">
            <span className="block truncate text-sm font-medium">{title}</span>
            <span className="hidden text-xs text-muted-foreground sm:block">{hint}</span>
          </span>
        </button>
      ))}
    </div>
  );
}
