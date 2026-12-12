import { useQuery } from '@tanstack/react-query';
import { useSettingsStore } from '@/hooks/useSettings';
import { useRouter } from '@/lib/router';
import { textQueryKey, textsApi } from '@/lib/api/texts';
import { chatDeck, primaryLanguage, readerDeck } from '@/lib/languages';
import { readerTags } from '@/lib/cardDestination';
import { useReaderStore } from '@/components/reader/readerStore';
import { usePdfSource } from '@/components/reader/sourceStore';
import { isPopupPage, usePopupLanguage } from '@/lib/popupPage';

export interface CardDestination {
  /** The language of the cards: the open Text's, else the active language. */
  language: string;
  /** Where a new card goes ('' when the language has no deck set). */
  deck: string;
  /** Tags that come with the destination (`reader`, `text::<slug>` in the Reader). */
  tags: string[];
}

/**
 * Where cards made on the current screen go. Chat: the active language's Chat deck, no
 * tags. Reader: the Text's language's Reader deck (Chat deck when unset), tagged `reader`
 * and, when a Text is open (reading it, or making cards from its PDF), `text::<slug of its
 * title>`. Photo word lists and exercises have no Text, so they carry only `reader`. The
 * Android popup: the Chat deck of the language its selection is written in, no tags.
 */
export function useCardDestination(): CardDestination {
  const settings = useSettingsStore((s) => s.settings);
  const path = useRouter((s) => s.path);
  const readingId = useReaderStore((s) => s.textId);
  const pdfTextId = usePdfSource((s) => s.pdf?.textId ?? null);
  const popupLanguage = usePopupLanguage((s) => s.language);

  const inReader = path.startsWith('/reader');
  const textId =
    path === '/reader/read' ? readingId : path === '/reader/pdf/cards' ? pdfTextId : null;
  // A read of the cache: the Reader (or the PDF upload) has already loaded the Text.
  const { data: text } = useQuery({
    queryKey: textQueryKey(textId ?? ''),
    queryFn: () => textsApi.get(textId ?? ''),
    enabled: false,
  });

  if (isPopupPage() && popupLanguage) {
    return { language: popupLanguage, deck: chatDeck(settings, popupLanguage), tags: [] };
  }
  const language = (textId && text?.language) || primaryLanguage(settings);
  if (!inReader) return { language, deck: chatDeck(settings, language), tags: [] };
  return {
    language,
    deck: readerDeck(settings, language),
    tags: readerTags(textId ? (text?.title ?? null) : null),
  };
}
