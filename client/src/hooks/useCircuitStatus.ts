import { useCallback } from 'react';
import { useQuery, useQueryClient, useMutation } from '@tanstack/react-query';
import { costApi } from '@/lib/api';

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

/** Force an immediate re-check (e.g. after a `circuit_open` SSE event). */
export function useRefreshCircuit() {
  const queryClient = useQueryClient();
  return useCallback(() => queryClient.invalidateQueries({ queryKey: CIRCUIT_KEY }), [queryClient]);
}
