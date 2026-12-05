import { useEffect, useMemo, useState } from 'react';
import { ankiApi } from '@/lib/api/anki';
import { useSessionCards } from '@/hooks/useSessionCards';

/**
 * Whether this word is already added (or queued) in the session, derived reactively from the
 * session store so it survives a page refresh, plus the un-queue action.
 */
export function useSessionStatus(word: string) {
  const sessionCards = useSessionCards();
  const wordKey = word.toLowerCase().trim();

  const sessionMatch = useMemo(
    () => sessionCards.cards.find((c) => c.word.toLowerCase().trim() === wordKey),
    [sessionCards.cards, wordKey]
  );
  const pendingMatch = useMemo(
    () => sessionCards.pendingQueue.find((c) => c.word.toLowerCase().trim() === wordKey),
    [sessionCards.pendingQueue, wordKey]
  );

  const isQueued = !!pendingMatch;
  const addedToDeck = sessionMatch?.deckName ?? pendingMatch?.deckName ?? null;
  const pendingQueueId = pendingMatch?.id ?? null;

  // Verify the session card still exists in Anki. Only a definitive "not found" removes it;
  // any other outcome (error, timeout, abort) leaves it in place flagged as unverified.
  // Deps are stable ids/functions only and nothing here retries, so a failure cannot re-fire it.
  const [unverified, setUnverified] = useState(false);
  const sessionNoteId = sessionMatch?.noteId;
  const sessionCardId = sessionMatch?.id;
  const removeSessionCard = sessionCards.removeCard;
  useEffect(() => {
    if (!sessionNoteId || !sessionCardId) return;
    const controller = new AbortController();
    ankiApi.verifyNote(sessionNoteId, controller.signal).then((outcome) => {
      if (controller.signal.aborted) return;
      setUnverified(outcome === 'unknown');
      if (outcome === 'missing') removeSessionCard(sessionCardId);
    });
    return () => controller.abort();
  }, [sessionNoteId, sessionCardId, removeSessionCard]);

  const { removeFromPendingQueue } = sessionCards;

  const handleRemoveFromQueue = () => {
    if (!pendingQueueId) return;
    removeFromPendingQueue(pendingQueueId);
  };

  return {
    sessionCards,
    isAdded: !!sessionMatch,
    isQueued,
    addedToDeck,
    unverified,
    handleRemoveFromQueue,
  };
}
