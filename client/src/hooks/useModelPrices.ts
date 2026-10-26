import { useEffect } from 'react';
import { useQuery } from '@tanstack/react-query';
import { costApi } from '@/lib/api/cost';
import { usePriceStore } from '@/lib/models';

const HOUR_MS = 60 * 60 * 1000;

/**
 * Keep model prices current: fetch at startup and every hour (a free GET; the server refreshes
 * from OpenRouter when its copy is an hour old). Prices shown before a call influence which
 * model people pick, so they follow OpenRouter rather than the bundled registry. Mount once.
 */
export function useModelPrices(): void {
  const { data } = useQuery({
    queryKey: ['model-prices'],
    queryFn: costApi.getModelPrices,
    staleTime: HOUR_MS,
    refetchInterval: HOUR_MS,
  });
  useEffect(() => {
    if (data) usePriceStore.setState({ prices: data.prices });
  }, [data]);
}
