import { useEffect } from 'react';

/**
 * Leave guard for screens holding paid work only in component state (Bulk photo and PDF).
 * A screen registers a warning while it has a running job or unsaved results; navigation asks
 * `confirmLeave()` first. The warning clears when the screen unmounts. Navigation only: this
 * never starts or retries a call.
 */
let warning: string | null = null;

export function useLeaveWarning(message: string | null): void {
  useEffect(() => {
    warning = message;
    return () => {
      if (warning === message) warning = null;
    };
  }, [message]);
}

/** True when it is fine to leave: no warning is set, or the user confirmed. */
export function confirmLeave(): boolean {
  return warning === null || window.confirm(warning);
}
