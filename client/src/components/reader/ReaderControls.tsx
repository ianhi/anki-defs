import type { ReactNode } from 'react';
import {
  Loader2,
  AlertTriangle,
  Languages,
  Rows3,
  Columns2,
  EyeOff,
  Brain,
  Hand,
} from 'lucide-react';
import { cn } from '@/lib/utils';
import type { KnownShare } from '@/lib/knownShare';
import type { ComprehensibilityProgress } from './useComprehensibility';
import type { TranslationMode } from './readerStore';
import { MARKER_CLASSES } from './SentenceView';

export function MismatchBanner({ message }: { message: string }) {
  return (
    <div className="flex items-start gap-2 p-3 rounded-md bg-yellow-50 dark:bg-yellow-500/10 border border-yellow-300 dark:border-yellow-500/30">
      <AlertTriangle className="h-4 w-4 text-yellow-700 dark:text-yellow-400 flex-shrink-0 mt-0.5" />
      <p className="text-sm text-yellow-900 dark:text-yellow-200 leading-snug">{message}</p>
    </div>
  );
}

interface ComprehensibilityToggleProps {
  enabled: boolean;
  isLoading: boolean;
  progress: ComprehensibilityProgress | null;
  /** Share of running words known (null until the check lands). */
  knownShare: KnownShare | null;
  onToggle: () => void;
}

export function ComprehensibilityToggle({
  enabled,
  isLoading,
  progress,
  knownShare,
  onToggle,
}: ComprehensibilityToggleProps) {
  const finalPct = knownShare?.pct ?? null;
  const partialPct =
    progress && progress.total > 0
      ? Math.round((progress.cacheKnown / progress.total) * 100)
      : null;

  let trailing: ReactNode = null;
  let label = 'Show which words are not yet in your Anki deck';
  if (enabled) {
    if (finalPct !== null && knownShare) {
      label = `Known: ${finalPct}% (${knownShare.knownTokens} of ${knownShare.totalTokens} words)`;
      trailing = <span className="tabular-nums">{finalPct}%</span>;
    } else if (progress) {
      label = `${progress.cacheKnown}/${progress.total} from your deck, looking up ${progress.needingAi} more…`;
      trailing = (
        <span className="inline-flex items-center gap-1 tabular-nums">
          <span>{partialPct}%</span>
          <Loader2 className="h-3 w-3 animate-spin" />
        </span>
      );
    } else if (isLoading) {
      label = 'Checking…';
      trailing = <Loader2 className="h-3 w-3 animate-spin" />;
    }
  }
  return (
    <button
      type="button"
      onClick={onToggle}
      title={label}
      aria-label={label}
      aria-pressed={enabled}
      className={cn(
        'inline-flex items-center gap-1.5 rounded-md border px-2 py-1.5 text-xs transition-colors',
        enabled
          ? 'bg-primary/15 border-border text-foreground'
          : 'bg-background border-border text-muted-foreground hover:bg-muted'
      )}
    >
      <Brain className="h-3.5 w-3.5" />
      <span>Highlight unknown</span>
      {trailing}
    </button>
  );
}

interface TranslationModeToggleProps {
  mode: TranslationMode;
  isLoading: boolean;
  onChange: (m: TranslationMode) => void;
}

export function TranslationModeToggle({ mode, isLoading, onChange }: TranslationModeToggleProps) {
  const opts: Array<{
    value: TranslationMode;
    icon: typeof EyeOff;
    short: string;
    long: string;
  }> = [
    { value: 'off', icon: EyeOff, short: 'Off', long: 'No English translation' },
    {
      value: 'inline',
      icon: Rows3,
      short: 'Below',
      long: 'English under each sentence',
    },
    {
      value: 'hidden',
      icon: Hand,
      short: 'Hold',
      long: 'English under each sentence, hidden until you press and hold it',
    },
    {
      value: 'parallel',
      icon: Columns2,
      short: 'Side',
      long: 'English in a parallel column',
    },
  ];

  return (
    <div className="inline-flex items-center gap-2">
      <div className="inline-flex items-center gap-1 text-xs text-muted-foreground">
        <Languages className="h-3.5 w-3.5" />
        <span>English:</span>
        {isLoading && <Loader2 className="h-3 w-3 animate-spin" />}
      </div>
      <div
        className="inline-flex items-center rounded-md border border-border bg-background overflow-hidden"
        role="group"
        aria-label="Translation display mode"
      >
        {opts.map(({ value, icon: Icon, short, long }) => {
          const active = mode === value;
          return (
            <button
              key={value}
              type="button"
              onClick={() => onChange(value)}
              title={long}
              aria-label={long}
              aria-pressed={active}
              className={cn(
                'flex items-center gap-1 px-2 py-1.5 text-xs transition-colors',
                active ? 'bg-primary/15 text-foreground' : 'text-muted-foreground hover:bg-muted'
              )}
            >
              <Icon className="h-3.5 w-3.5" />
              <span>{short}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}

/** The word markers, styled as they appear in the text. Always shown, so nothing shifts. */
export function MarkerLegend() {
  return (
    <p className="flex gap-3 text-xs text-muted-foreground">
      <span className={MARKER_CLASSES.unknown}>new</span>
      <span className={MARKER_CLASSES.lookedUp}>looked up</span>
      <span className={MARKER_CLASSES.added}>added</span>
    </p>
  );
}
