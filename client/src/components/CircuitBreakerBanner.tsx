import { AlertTriangle, X } from 'lucide-react';
import { useState } from 'react';
import { cn } from '@/lib/utils';
import {
  useCircuitStatus,
  useCircuitTripListener,
  useResetCircuit,
} from '@/hooks/useCircuitStatus';
import { Button } from './ui/Button';

/**
 * Global alert shown when the AI cost circuit breaker trips. Renders the
 * breaker's plain-language notice plus actionable advice and, for a latched
 * (hourly) trip, a manual reset button. Mounted once at the app root, where it
 * also listens for trips the API layer sees (429 / `circuit_open`) and re-polls at once.
 */
export function CircuitBreakerBanner() {
  const { data } = useCircuitStatus();
  useCircuitTripListener();
  const reset = useResetCircuit();
  const [dismissedMessage, setDismissedMessage] = useState<string | null>(null);

  // An open breaker, or a bulk job just refused for not fitting the allowance.
  const notice = data?.open ? data.notice : (data?.refusal ?? null);
  if (!data || !notice) return null;
  const critical = notice.severity === 'critical';

  // A transient (cooldown or refusal) warning is dismissible; a latched
  // critical one is not — it needs the user to act, so it stays until reset.
  if (dismissedMessage === notice.message && !critical) return null;

  const stormWindows = data.windows
    .map(
      (w) =>
        `${w.limit} per ${w.seconds >= 60 ? `${Math.round(w.seconds / 60)} min` : `${w.seconds} s`}`
    )
    .join(', ');

  return (
    <div
      role="alert"
      className={cn(
        'flex items-start gap-3 px-4 py-3 text-sm border-b',
        critical
          ? 'bg-red-50 border-red-300 text-red-900 dark:bg-red-950/40 dark:border-red-900 dark:text-red-100'
          : 'bg-amber-50 border-amber-300 text-amber-900 dark:bg-amber-950/40 dark:border-amber-900 dark:text-amber-100'
      )}
    >
      <AlertTriangle className="h-5 w-5 flex-shrink-0 mt-0.5" />
      <div className="min-w-0 flex-1 space-y-1.5">
        <p className="font-semibold">{notice.title}</p>
        <p className="opacity-90">{notice.message}</p>
        <ul className="list-disc pl-5 space-y-0.5 opacity-90">
          {notice.advice.map((line, i) => (
            <li key={i}>{line}</li>
          ))}
        </ul>
        <p className="text-xs opacity-60">
          Limits: {stormWindows} for ordinary use; batch jobs get {data.plan.limit} calls per{' '}
          {Math.round(data.plan.seconds / 60)} min.
        </p>
        {notice.retryAfter != null && (
          <p className="opacity-75">
            Auto-resumes in about {Math.ceil(notice.retryAfter)}s if nothing is looping.
          </p>
        )}
        {notice.latched && (
          <div className="pt-1">
            <Button
              size="sm"
              variant="outline"
              disabled={reset.isPending}
              onClick={() => reset.mutate()}
            >
              {reset.isPending ? 'Resetting…' : 'Reset & allow AI requests'}
            </Button>
          </div>
        )}
      </div>
      {!critical && (
        <button
          aria-label="Dismiss"
          className="flex-shrink-0 opacity-60 hover:opacity-100"
          onClick={() => setDismissedMessage(notice.message)}
        >
          <X className="h-4 w-4" />
        </button>
      )}
    </div>
  );
}
