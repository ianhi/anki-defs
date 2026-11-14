import type { ComponentType } from 'react';

export interface OptionTile<K extends string> {
  key: K;
  title: string;
  hint: string;
  icon: ComponentType<{ className?: string }>;
}

/**
 * Equal-weight choice tiles for a mode's home screen: rows on a phone, side by side from
 * `sm`. Fixed minimum height, so nothing moves.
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
      className={options.length === 3 ? 'grid gap-3 sm:grid-cols-3' : 'grid gap-3 sm:grid-cols-2'}
    >
      {options.map(({ key, title, hint, icon: Icon }) => (
        <button
          key={key}
          type="button"
          onClick={() => onSelect(key)}
          className="flex min-h-20 items-center gap-3 rounded-md border border-border bg-card p-3 text-left transition-colors hover:bg-muted sm:flex-col sm:items-start sm:justify-center"
        >
          <Icon className="h-5 w-5 shrink-0 text-muted-foreground" />
          <span className="min-w-0">
            <span className="block text-sm font-medium">{title}</span>
            <span className="block text-xs text-muted-foreground">{hint}</span>
          </span>
        </button>
      ))}
    </div>
  );
}
