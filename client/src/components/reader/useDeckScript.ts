import { useCardDestination } from '@/hooks/useCardDestination';
import { useLanguages } from '@/hooks/useAnki';

/** The active language and the script it is written in (for the text-layer check). */
export function useDeckScript(): { language: string; script: string | undefined } {
  const { language } = useCardDestination();
  const { data: languages } = useLanguages();
  return { language, script: languages?.find((l) => l.code === language)?.script };
}
