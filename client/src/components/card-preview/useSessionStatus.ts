import { useEffect, useMemo, useState } from 'react';
import { createLogger } from '@/lib/logger';
import { useDeleteNote } from '@/hooks/useAnki';
import { ankiApi } from '@/lib/api/anki';
import { useSessionCards } from '@/hooks/useSessionCards';

const log = createLogger('CardPreview');

/**
 * Whether this word is already added (or queued) in the session, derived reactively from the
 * session store so it survives a page refresh, plus undo / un-queue actions.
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
  const addedNoteId = sessionMatch?.noteId ?? null;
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

  const deleteNote = useDeleteNote();
  const { removeCard, removeFromPendingQueue } = sessionCards;

  const handleUndo = async () => {
    if (!addedNoteId || !sessionMatch) return;

    try {
      await deleteNote.mutateAsync(addedNoteId);
      removeCard(sessionMatch.id);
    } catch (error) {
      log.error('Failed to undo card:', error);
    }
  };

  const handleRemoveFromQueue = () => {
    if (!pendingQueueId) return;
    removeFromPendingQueue(pendingQueueId);
  };

  return {
    sessionCards,
    isAdded: !!sessionMatch,
    isQueued,
    addedToDeck,
    addedNoteId,
    unverified,
    undoPending: deleteNote.isPending,
    handleUndo,
    handleRemoveFromQueue,
  };
}
