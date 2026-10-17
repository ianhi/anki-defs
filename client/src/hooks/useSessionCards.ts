import { create } from 'zustand';
import type { CardContent, SessionCard, PendingCard } from 'shared';
import { generateId } from '@/lib/utils';
import { sessionApi } from '@/lib/api/session';
import { mergeServerState, type SyncList, type SyncOp } from '@/lib/sessionSync';
import { createLogger } from '@/lib/logger';

const log = createLogger('Session');

interface SessionCardsState {
  cards: SessionCard[];
  pendingQueue: PendingCard[];
  loaded: boolean;
  /** Local changes the server has not confirmed (in flight, or failed and awaiting retry). */
  ops: SyncOp[];
  /** Monotonic counter ordering fetch starts against write confirmations. */
  seq: number;

  // Load from server (merges with unconfirmed local changes instead of replacing them)
  fetchState: () => Promise<void>;

  // Actions (optimistic local update + server call tracked as a pending op)
  addCard: (card: CardContent, deckName: string, modelName: string, noteId: number) => void;
  removeCard: (id: string) => void;
  clearCards: () => void;
  /** User-triggered retry of a failed write for this item id. Never called automatically. */
  retrySave: (id: string) => void;

  addToPendingQueue: (card: CardContent, deckName: string, modelName: string) => string;
  removeFromPendingQueue: (id: string) => void;
  hasWord: (word: string) => boolean;
  getWordsByLemma: () => Set<string>;
}

let nextOpId = 1;

function sendOp(op: SyncOp): Promise<unknown> {
  if (op.list === 'cards') {
    return op.kind === 'add'
      ? sessionApi.addCard(op.item as SessionCard)
      : sessionApi.removeCard(op.item.id);
  }
  return op.kind === 'add'
    ? sessionApi.addPending(op.item as PendingCard)
    : sessionApi.removePending(op.item.id);
}

export const useSessionCards = create<SessionCardsState>()((set, get) => {
  /** Settle or fail the op with this opId, unless a newer op for the item has replaced it. */
  const finish = (opId: number, status: 'settled' | 'failed') =>
    set((state) => {
      const op = state.ops.find((o) => o.opId === opId);
      if (!op) return {};
      const seq = status === 'settled' ? state.seq + 1 : state.seq;
      const ops = state.ops.map((o) =>
        o.opId === opId ? { ...o, status, settledSeq: status === 'settled' ? seq : 0 } : o
      );
      // A failed remove means the item still exists on the server: show it again, flagged.
      if (status === 'failed' && op.kind === 'remove') {
        if (op.list === 'cards' && !state.cards.some((c) => c.id === op.item.id)) {
          return { seq, ops, cards: [...state.cards, op.item as SessionCard] };
        }
        if (op.list === 'pending' && !state.pendingQueue.some((c) => c.id === op.item.id)) {
          return { seq, ops, pendingQueue: [...state.pendingQueue, op.item as PendingCard] };
        }
      }
      return { seq, ops };
    });

  /** Register an op (replacing any older op for the same item) and send it. */
  const run = (list: SyncList, kind: SyncOp['kind'], item: SessionCard | PendingCard) => {
    const op: SyncOp = { opId: nextOpId++, list, kind, item, status: 'saving', settledSeq: 0 };
    set((state) => ({
      ops: [...state.ops.filter((o) => !(o.list === list && o.item.id === item.id)), op],
    }));
    sendOp(op).then(
      () => finish(op.opId, 'settled'),
      (err) => {
        log.error(`Failed to persist ${list} ${kind} to server:`, err);
        finish(op.opId, 'failed');
      }
    );
  };

  return {
    cards: [],
    pendingQueue: [],
    loaded: false,
    ops: [],
    seq: 0,

    fetchState: async () => {
      const startSeq = get().seq;
      try {
        const server = await sessionApi.getState();
        set((state) => {
          const merged = mergeServerState(server, state.ops, startSeq);
          return {
            cards: merged.state.cards,
            pendingQueue: merged.state.pendingQueue,
            ops: merged.ops,
            loaded: true,
          };
        });
      } catch (err) {
        log.error('Failed to fetch state from server:', err);
        set({ loaded: true });
      }
    },

    addCard: (card, deckName, modelName, noteId) => {
      const sessionCard: SessionCard = {
        word: card.word,
        definition: card.definition,
        nativeDefinition: card.nativeDefinition,
        exampleSentence: card.exampleSentence,
        sentenceTranslation: card.sentenceTranslation,
        id: generateId(),
        createdAt: Date.now(),
        noteId,
        deckName,
        modelName,
      };
      set((state) => ({ cards: [...state.cards, sessionCard] }));
      run('cards', 'add', sessionCard);
    },

    removeCard: (id) => {
      const item = get().cards.find((c) => c.id === id);
      set((state) => ({ cards: state.cards.filter((c) => c.id !== id) }));
      if (item) run('cards', 'remove', item);
    },

    clearCards: () => {
      set({ cards: [], pendingQueue: [], ops: [] });
      sessionApi.clear().catch((err) => {
        log.error('Failed to clear session on server:', err);
      });
    },

    retrySave: (id) => {
      const op = get().ops.find((o) => o.status === 'failed' && o.item.id === id);
      if (!op) return;
      // A retried remove hides the item again; a retried add keeps it shown.
      if (op.kind === 'remove') {
        set((state) => ({
          cards: state.cards.filter((c) => c.id !== id),
          pendingQueue: state.pendingQueue.filter((c) => c.id !== id),
        }));
      }
      run(op.list, op.kind, op.item);
    },

    addToPendingQueue: (card, deckName, modelName) => {
      const id = generateId();
      const pendingCard: PendingCard = {
        word: card.word,
        definition: card.definition,
        nativeDefinition: card.nativeDefinition,
        exampleSentence: card.exampleSentence,
        sentenceTranslation: card.sentenceTranslation,
        id,
        createdAt: Date.now(),
        deckName,
        modelName,
      };
      set((state) => ({ pendingQueue: [...state.pendingQueue, pendingCard] }));
      run('pending', 'add', pendingCard);
      return id;
    },

    removeFromPendingQueue: (id) => {
      const item = get().pendingQueue.find((c) => c.id === id);
      set((state) => ({ pendingQueue: state.pendingQueue.filter((c) => c.id !== id) }));
      if (item) run('pending', 'remove', item);
    },

    hasWord: (word) => {
      const state = get();
      const normalizedWord = word.toLowerCase().trim();
      return (
        state.cards.some((c) => c.word.toLowerCase().trim() === normalizedWord) ||
        state.pendingQueue.some((c) => c.word.toLowerCase().trim() === normalizedWord)
      );
    },

    getWordsByLemma: () => {
      const state = get();
      const words = new Set<string>();
      state.cards.forEach((c) => words.add(c.word.toLowerCase().trim()));
      state.pendingQueue.forEach((c) => words.add(c.word.toLowerCase().trim()));
      return words;
    },
  };
});

// Initialization — fetch on startup, refetch on tab focus, poll as safety net
let initialized = false;

export function initSessionCards(): () => void {
  if (initialized) return () => {};
  initialized = true;

  useSessionCards.getState().fetchState();

  const handleVisibility = () => {
    if (document.visibilityState === 'visible') {
      useSessionCards.getState().fetchState();
    }
  };
  document.addEventListener('visibilitychange', handleVisibility);

  const intervalId = setInterval(() => {
    if (document.visibilityState === 'visible') {
      useSessionCards.getState().fetchState();
    }
  }, 30_000);

  return () => {
    document.removeEventListener('visibilitychange', handleVisibility);
    clearInterval(intervalId);
    initialized = false;
  };
}
