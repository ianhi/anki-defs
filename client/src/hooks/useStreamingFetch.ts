import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

/**
 * Encapsulates the abort-previous-then-start pattern used by every
 * SSE-consuming caller in this app. The hook owns the AbortController and:
 *
 *   - aborts the previous run when a new one starts
 *   - aborts on unmount
 *   - silently swallows AbortError on a stale controller
 *   - calls onEvent for each event while the controller is still current
 *   - calls onError on real failures
 *   - tracks loading state
 *
 * Use it like:
 *
 *   const { run, isRunning, abort } = useStreamingFetch<MyEvent>();
 *   run(
 *     (signal) => myApi.stream(args, signal),
 *     {
 *       onEvent: (e) => handleEvent(e),
 *       onError: (msg) => setError(msg),
 *     },
 *   );
 */
export function useStreamingFetch<E>() {
  const controllerRef = useRef<AbortController | null>(null);
  const [isRunning, setIsRunning] = useState(false);

  useEffect(() => {
    return () => {
      controllerRef.current?.abort();
      controllerRef.current = null;
    };
  }, []);

  const abort = useCallback(() => {
    controllerRef.current?.abort();
    controllerRef.current = null;
    setIsRunning(false);
  }, []);

  const run = useCallback(
    (
      start: (signal: AbortSignal) => AsyncIterable<E>,
      handlers: {
        onEvent: (event: E) => void;
        onError?: (msg: string) => void;
        onSettled?: () => void;
      }
    ) => {
      controllerRef.current?.abort();
      const controller = new AbortController();
      controllerRef.current = controller;
      setIsRunning(true);

      void (async () => {
        try {
          for await (const event of start(controller.signal)) {
            if (controller.signal.aborted) return;
            handlers.onEvent(event);
          }
        } catch (err) {
          if (controller.signal.aborted) return;
          if (err instanceof Error && err.name === 'AbortError') return;
          handlers.onError?.(err instanceof Error ? err.message : 'Request failed');
        } finally {
          if (controllerRef.current === controller) {
            controllerRef.current = null;
            setIsRunning(false);
          }
          if (!controller.signal.aborted) handlers.onSettled?.();
        }
      })();
    },
    []
  );

  // Return a STABLE object. `run` and `abort` never change; the identity
  // only flips when `isRunning` does (twice per request). Returning a fresh
  // object literal every render is a footgun: a consumer that lists this
  // value in a useEffect dependency array would re-fire the effect on every
  // render. That is exactly what produced an unbounded abort-and-restart
  // request loop in the Reader's comprehensibility check.
  return useMemo(() => ({ run, abort, isRunning }), [run, abort, isRunning]);
}
