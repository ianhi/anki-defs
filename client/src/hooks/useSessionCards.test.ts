import { describe, it, expect, beforeEach, vi } from 'vitest';

// Stub the minimal DOM APIs that useSessionCards.ts uses at module scope
// (document.addEventListener, document.visibilityState, setInterval)
if (typeof document === 'undefined') {
  // @ts-expect-error -- minimal stub for Node environment
  globalThis.document = {
    addEventListener: vi.fn(),
    visibilityState: 'hidden',
  };
}

// Mock the API module before importing the store
vi.mock('@/lib/api/session', () => ({
  sessionApi: {
    getState: vi.fn().mockResolvedValue({ cards: [], pendingQueue: [] }),
    addCard: vi.fn().mockResolvedValue(undefined),
    removeCard: vi.fn().mockResolvedValue(undefined),
    addPending: vi.fn().mockResolvedValue(undefined),
    removePending: vi.fn().mockResolvedValue(undefined),
    clear: vi.fn().mockResolvedValue(undefined),
  },
}));

// Mock generateId to return predictable values
let idCounter = 0;
vi.mock('@/lib/utils', () => ({
  generateId: () => `test-id-${++idCounter}`,
}));

// Import after mocks are set up
const { useSessionCards } = await import('./useSessionCards');
const { sessionApi } = await import('@/lib/api/session');

describe('useSessionCards store', () => {
  beforeEach(() => {
    idCounter = 0;
    // Reset store state
    useSessionCards.setState({ cards: [], pendingQueue: [], loaded: false, ops: [], seq: 0 });
  });

  describe('addCard', () => {
    it('adds a card to state', () => {
      useSessionCards.getState().addCard(
        {
          word: 'বাজার',
          definition: 'market',
          nativeDefinition: 'হাট',
          exampleSentence: 'বাজারে যাও।',
          sentenceTranslation: 'Go to the market.',
        },
        'Bangla',
        'Bangla (and reversed)',
        12345
      );

      const state = useSessionCards.getState();
      expect(state.cards).toHaveLength(1);
      expect(state.cards[0]!.word).toBe('বাজার');
      expect(state.cards[0]!.noteId).toBe(12345);
      expect(state.cards[0]!.deckName).toBe('Bangla');
      expect(state.cards[0]!.id).toBe('test-id-1');
    });
  });

  describe('removeCard', () => {
    it('only removes the matching card', () => {
      const content = {
        word: 'a',
        definition: 'b',
        nativeDefinition: '',
        exampleSentence: '',
        sentenceTranslation: '',
      };
      useSessionCards.getState().addCard(content, 'D', 'M', 1);
      useSessionCards.getState().addCard({ ...content, word: 'keep' }, 'D', 'M', 2);

      const firstId = useSessionCards.getState().cards[0]!.id;
      useSessionCards.getState().removeCard(firstId);

      const remaining = useSessionCards.getState().cards;
      expect(remaining).toHaveLength(1);
      expect(remaining[0]!.word).toBe('keep');
    });
  });

  describe('clearCards', () => {
    it('clears all cards and pending', () => {
      const content = {
        word: 'test',
        definition: 'test',
        nativeDefinition: '',
        exampleSentence: '',
        sentenceTranslation: '',
      };
      useSessionCards.getState().addCard(content, 'D', 'M', 1);
      useSessionCards.getState().addToPendingQueue(content, 'D', 'M');

      useSessionCards.getState().clearCards();

      const state = useSessionCards.getState();
      expect(state.cards).toEqual([]);
      expect(state.pendingQueue).toEqual([]);
    });
  });

  describe('addToPendingQueue / removeFromPendingQueue', () => {
    it('adds to pending queue and returns id', () => {
      const id = useSessionCards.getState().addToPendingQueue(
        {
          word: 'পানি',
          definition: 'water',
          nativeDefinition: '',
          exampleSentence: '',
          sentenceTranslation: '',
        },
        'Deck',
        'Model'
      );

      expect(id).toBeTruthy();
      const state = useSessionCards.getState();
      expect(state.pendingQueue).toHaveLength(1);
      expect(state.pendingQueue[0]!.word).toBe('পানি');
    });

    it('removes from pending queue by id', () => {
      const id = useSessionCards.getState().addToPendingQueue(
        {
          word: 'test',
          definition: 'test',
          nativeDefinition: '',
          exampleSentence: '',
          sentenceTranslation: '',
        },
        'D',
        'M'
      );

      useSessionCards.getState().removeFromPendingQueue(id);
      expect(useSessionCards.getState().pendingQueue).toHaveLength(0);
    });
  });

  describe('hasWord', () => {
    it('returns true when word is in cards', () => {
      useSessionCards.getState().addCard(
        {
          word: 'বাজার',
          definition: 'market',
          nativeDefinition: '',
          exampleSentence: '',
          sentenceTranslation: '',
        },
        'D',
        'M',
        1
      );

      expect(useSessionCards.getState().hasWord('বাজার')).toBe(true);
    });

    it('returns true when word is in pending queue', () => {
      useSessionCards.getState().addToPendingQueue(
        {
          word: 'পানি',
          definition: 'water',
          nativeDefinition: '',
          exampleSentence: '',
          sentenceTranslation: '',
        },
        'D',
        'M'
      );

      expect(useSessionCards.getState().hasWord('পানি')).toBe(true);
    });

    it('returns false for absent words', () => {
      expect(useSessionCards.getState().hasWord('nonexistent')).toBe(false);
    });

    it('is case-insensitive', () => {
      useSessionCards.getState().addCard(
        {
          word: 'Hello',
          definition: 'greeting',
          nativeDefinition: '',
          exampleSentence: '',
          sentenceTranslation: '',
        },
        'D',
        'M',
        1
      );

      expect(useSessionCards.getState().hasWord('hello')).toBe(true);
      expect(useSessionCards.getState().hasWord('HELLO')).toBe(true);
    });

    it('trims whitespace', () => {
      useSessionCards.getState().addCard(
        {
          word: 'test',
          definition: 'test',
          nativeDefinition: '',
          exampleSentence: '',
          sentenceTranslation: '',
        },
        'D',
        'M',
        1
      );

      expect(useSessionCards.getState().hasWord('  test  ')).toBe(true);
    });
  });

  describe('getWordsByLemma', () => {
    it('returns set of all words from cards and pending', () => {
      const content = {
        definition: 'test',
        nativeDefinition: '',
        exampleSentence: '',
        sentenceTranslation: '',
      };
      useSessionCards.getState().addCard({ ...content, word: 'বাজার' }, 'D', 'M', 1);
      useSessionCards.getState().addToPendingQueue({ ...content, word: 'পানি' }, 'D', 'M');

      const words = useSessionCards.getState().getWordsByLemma();
      expect(words).toBeInstanceOf(Set);
      expect(words.has('বাজার')).toBe(true);
      expect(words.has('পানি')).toBe(true);
      expect(words.size).toBe(2);
    });

    it('normalizes to lowercase', () => {
      useSessionCards.getState().addCard(
        {
          word: 'Hello',
          definition: 'test',
          nativeDefinition: '',
          exampleSentence: '',
          sentenceTranslation: '',
        },
        'D',
        'M',
        1
      );

      const words = useSessionCards.getState().getWordsByLemma();
      expect(words.has('hello')).toBe(true);
      expect(words.has('Hello')).toBe(false);
    });
  });
});

describe('refresh vs unconfirmed local changes', () => {
  const content = {
    word: 'w',
    definition: 'd',
    nativeDefinition: '',
    exampleSentence: '',
    sentenceTranslation: '',
  };
  const flush = () => new Promise((r) => setTimeout(r, 0));
  const never = () => new Promise<never>(() => {});
  const store = () => useSessionCards.getState();

  beforeEach(() => {
    useSessionCards.setState({ cards: [], pendingQueue: [], loaded: false, ops: [], seq: 0 });
    vi.mocked(sessionApi.addCard).mockClear();
    vi.mocked(sessionApi.addCard).mockResolvedValue(undefined as never);
    vi.mocked(sessionApi.removeCard).mockResolvedValue(undefined as never);
  });

  it('keeps a card whose add is still in flight when a stale snapshot arrives', async () => {
    vi.mocked(sessionApi.addCard).mockImplementationOnce(never);
    store().addCard(content, 'D', 'M', 1);
    vi.mocked(sessionApi.getState).mockResolvedValueOnce({ cards: [], pendingQueue: [] });

    await store().fetchState();

    expect(store().cards).toHaveLength(1);
  });

  it('keeps a card added and confirmed while the fetch was in flight', async () => {
    let resolveFetch!: (v: { cards: never[]; pendingQueue: never[] }) => void;
    vi.mocked(sessionApi.getState).mockImplementationOnce(
      () => new Promise((r) => (resolveFetch = r))
    );
    const fetching = store().fetchState();
    store().addCard(content, 'D', 'M', 1);
    await flush(); // add confirmed before the (older) snapshot lands
    resolveFetch({ cards: [], pendingQueue: [] });
    await fetching;

    expect(store().cards).toHaveLength(1);
  });

  it('keeps a card hidden while its removal is in flight', async () => {
    store().addCard(content, 'D', 'M', 1);
    await flush();
    const card = store().cards[0]!;
    vi.mocked(sessionApi.removeCard).mockImplementationOnce(never);
    store().removeCard(card.id);
    vi.mocked(sessionApi.getState).mockResolvedValueOnce({ cards: [card], pendingQueue: [] });

    await store().fetchState();

    expect(store().cards).toEqual([]);
  });

  it('drops confirmed changes once a later snapshot reflects them', async () => {
    store().addCard(content, 'D', 'M', 1);
    await flush();
    const card = store().cards[0]!;
    vi.mocked(sessionApi.getState).mockResolvedValueOnce({ cards: [card], pendingQueue: [] });

    await store().fetchState();

    expect(store().ops).toEqual([]);
    expect(store().cards).toEqual([card]);
  });

  it('keeps a failed add visible and lets the user retry it', async () => {
    vi.mocked(sessionApi.addCard).mockRejectedValueOnce(new Error('offline'));
    store().addCard(content, 'D', 'M', 1);
    await flush();
    const id = store().cards[0]!.id;
    vi.mocked(sessionApi.getState).mockResolvedValueOnce({ cards: [], pendingQueue: [] });
    await store().fetchState();

    expect(store().cards).toHaveLength(1);
    expect(store().ops[0]!.status).toBe('failed');
    expect(sessionApi.addCard).toHaveBeenCalledTimes(1); // no automatic retry

    store().retrySave(id);
    await flush();

    expect(sessionApi.addCard).toHaveBeenCalledTimes(2);
    expect(store().ops[0]!.status).toBe('settled');
  });

  it('shows a card again, flagged, when its removal fails, and retry removes it', async () => {
    store().addCard(content, 'D', 'M', 1);
    await flush();
    const id = store().cards[0]!.id;
    vi.mocked(sessionApi.removeCard).mockRejectedValueOnce(new Error('offline'));
    store().removeCard(id);
    await flush();

    expect(store().cards.map((c) => c.id)).toEqual([id]);
    expect(store().ops.find((o) => o.item.id === id)!.status).toBe('failed');

    store().retrySave(id);
    await flush();

    expect(store().cards).toEqual([]);
  });
});
