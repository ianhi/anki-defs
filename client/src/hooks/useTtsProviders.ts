import { useQuery } from '@tanstack/react-query';
import { ttsApi } from '@/lib/api/tts';

/** Provider registry from the server. Static metadata, so cached forever. */
export function useTtsProviders(enabled = true) {
  const { data } = useQuery({
    queryKey: ['tts', 'providers'],
    queryFn: ttsApi.getProviders,
    staleTime: Infinity,
    enabled,
  });
  return data?.providers;
}
