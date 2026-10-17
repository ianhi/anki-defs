import { Button } from './ui/Button';

export type Mode = 'chat' | 'reader' | 'bulk';

const MODES: ReadonlyArray<{ key: Mode; label: string }> = [
  { key: 'chat', label: 'Chat' },
  { key: 'reader', label: 'Reader' },
  { key: 'bulk', label: 'Bulk' },
];

/**
 * The app's mode switch: a labelled segmented control. Tapping the active non-Chat mode
 * returns to Chat (Chat is home). The active segment is filled; sizes don't change with it,
 * so nothing shifts.
 */
export function ModeSwitch({ mode, onChange }: { mode: Mode; onChange: (next: Mode) => void }) {
  return (
    <div
      role="group"
      aria-label="Mode"
      className="flex flex-shrink-0 rounded-md border border-border"
    >
      {MODES.map(({ key, label }) => (
        <Button
          key={key}
          type="button"
          size="sm"
          variant={mode === key ? 'default' : 'ghost'}
          aria-pressed={mode === key}
          onClick={() => onChange(key !== 'chat' && mode === key ? 'chat' : key)}
          className="h-7 px-2 shadow-none sm:h-8 sm:px-3 sm:text-sm"
        >
          {label}
        </Button>
      ))}
    </div>
  );
}
