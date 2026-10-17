import { useCallback, useEffect } from 'react';
import { useQuery, useQueryClient, useMutation } from '@tanstack/react-query';
import { costApi } from '@/lib/api/cost';
import { setCircuitTripListener } from '@/lib/api/core';

const CIRCUIT_KEY = ['ai', 'circuit'] as const;

/**
 * Polls the AI cost circuit-breaker state so the app can warn the user when
 * paid requests are being blocked. Polls slowly when healthy (the poll itself
 * is a cheap, non-AI call) and faster when tripped so the cooldown countdown
 * and auto-recovery stay current.
 */
export function useCircuitStatus() {
  return useQuery({
    queryKey: CIRCUIT_KEY,
    queryFn: costApi.getCircuit,
    refetchInterval: (query) => (query.state.data?.open ? 5000 : 30000),
    refetchOnWindowFocus: true,
  });
}

export function useResetCircuit() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: costApi.resetCircuit,
    onSuccess: (res) => {
      queryClient.setQueryData(CIRCUIT_KEY, res.status);
    },
  });
}

/**
 * Mount once at the app root: any 429 or `circuit_open` event seen by the API
 * layer re-polls the breaker so the banner appears immediately. Observes only;
 * nothing is retried.
 */
export function useCircuitTripListener() {
  const refresh = useRefreshCircuit();
  useEffect(() => {
    setCircuitTripListener(() => void refresh());
    return () => setCircuitTripListener(null);
  }, [refresh]);
}

/** Force an immediate re-check of the breaker state. */
export function useRefreshCircuit() {
  const queryClient = useQueryClient();
  return useCallback(() => queryClient.invalidateQueries({ queryKey: CIRCUIT_KEY }), [queryClient]);
}
