import type { ReactNode } from 'react';
import { AlertTriangle, X } from 'lucide-react';
import { cn } from '@/lib/utils';

/** Shared shell for the full-width alert banners at the top of the app. */
export function AlertBanner({
  tone,
  title,
  children,
  onDismiss,
}: {
  tone: 'critical' | 'warning';
  title: string;
  children: ReactNode;
  onDismiss?: () => void;
}) {
  return (
    <div
      role="alert"
      className={cn(
        'flex items-start gap-3 px-4 py-3 text-sm border-b',
        tone === 'critical'
          ? 'bg-red-50 border-red-300 text-red-900 dark:bg-red-950/40 dark:border-red-900 dark:text-red-100'
          : 'bg-amber-50 border-amber-300 text-amber-900 dark:bg-amber-950/40 dark:border-amber-900 dark:text-amber-100'
      )}
    >
      <AlertTriangle className="h-5 w-5 flex-shrink-0 mt-0.5" />
      <div className="min-w-0 flex-1 space-y-1.5">
        <p className="font-semibold">{title}</p>
        {children}
      </div>
      {onDismiss && (
        <button
          aria-label="Dismiss"
          className="flex-shrink-0 opacity-60 hover:opacity-100"
          onClick={onDismiss}
        >
          <X className="h-4 w-4" />
        </button>
      )}
    </div>
  );
}
