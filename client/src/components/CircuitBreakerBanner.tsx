import { useState } from 'react';
import {
  useCircuitStatus,
  useCircuitTripListener,
  useResetCircuit,
} from '@/hooks/useCircuitStatus';
import { Button } from './ui/Button';
import { AlertBanner } from './AlertBanner';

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
    <AlertBanner
      tone={critical ? 'critical' : 'warning'}
      title={notice.title}
      onDismiss={critical ? undefined : () => setDismissedMessage(notice.message)}
    >
      <p className="opacity-90">{notice.message}</p>
      <ul className="list-disc pl-5 space-y-0.5 opacity-90">
        {notice.advice.map((line, i) => (
          <li key={i}>{line}</li>
        ))}
      </ul>
      <p className="text-xs opacity-60">
        Limits: {stormWindows} for ordinary use; batch jobs get {data.plan.limit} calls per{' '}
        {Math.round(data.plan.seconds / 60)} min. Speech is capped at{' '}
        {data.ttsChars.limit.toLocaleString()} characters per{' '}
        {Math.round(data.ttsChars.seconds / 3600)} h ({data.ttsChars.used.toLocaleString()} used).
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
    </AlertBanner>
  );
}
