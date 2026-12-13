import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';
import type { StoryNewWord, TextKind } from 'shared';
import { READER_STORAGE_KEY } from '@/lib/storage-keys';
import { sharedStateStorage } from '@/lib/popupPage';

/** A Reader screen other than reading: the home (four options) or one option (lib/router.ts). */
export type ReaderView = 'home' | 'paste' | 'photo' | 'pdf' | 'story';

/**
 * How the English shows: not at all, under each sentence, under each sentence but concealed
 * until pressed and held (self-test), or in a parallel column.
 */
export type TranslationMode = 'off' | 'inline' | 'hidden' | 'parallel';

export interface ComprehensibilityCache {
  passage: string;
  deck: string;
  total: number;
  knownCount: number;
  unknownSurfaces: string[];
  /** Names and words marked "Name": neither known nor new, never highlighted. */
  nameSurfaces: string[];
  /** The new words by dictionary form, glossed; the header count and chips read this. */
  newWords: StoryNewWord[];
}

/** What the Paste screen's Read does with the box. */
export type PasteTarget =
  | { kind: 'new' }
  | { kind: 'addPage'; textId: string; after: string | null }
  | { kind: 'edit'; textId: string; pageId: string };

interface ReaderPersistedState {
  /** The open Text (its pages come from the server) and the page shown (null: where the
   *  Text was left). */
  textId: string | null;
  pageId: string | null;
  /** The "Paste text" box. `target` says what Read does with it: a new Text, a new page of
   *  the open Text, or the open Text's page `pageId` edited. */
  draft: string;
  target: PasteTarget;
  translationMode: TranslationMode;
  showComprehensibility: boolean;
  /** "Highlight unknown" checks each newly shown page by itself (may be a paid call); off by
   *  default, so a page is checked only on a tap. Not reset. */
  autoCheckPages: boolean;
  comprehensibilityCache: ComprehensibilityCache | null;
  /**
   * Attempt keys of paid auto-runs that started and never produced a cached result
   * (failed, aborted, or the page reloaded mid-request). Persisted so a reload cannot
   * silently re-fire them: a marked key waits for an explicit Retry click.
   */
  failedAttempts: string[];
  /** The "tap a word" hint shows above the passage until the first lookup ever; not reset. */
  lookupHintSeen: boolean;
  /** Reading text size (1 = 16px base), set by pinching the passage; not reset. */
  textScale: number;
}

interface ReaderStore extends ReaderPersistedState {
  /** The Text whose pages are translated as they are shown: set by picking a mode or tapping
   *  "Translate page" on it, cleared when a Text is opened, so opening never translates. */
  translateArmedFor: string | null;
  /** Translate the open Text's pages from now on (a tap). */
  armTranslation: () => void;
  /** Open a Text at a page (the caller navigates). A story turns highlight-unknown on. */
  openText: (id: string, kind: TextKind, pageId: string | null) => void;
  /** Show another page of the open Text. */
  setPage: (pageId: string) => void;
  setDraft: (draft: string) => void;
  /** Start the Paste screen on a new text (a draft left there stays). */
  startPaste: () => void;
  /** Start the Paste screen on a new page of the open Text, after page `after`. */
  startAddPage: (after: string | null) => void;
  /** Start the Paste screen on one page of the open Text. */
  startEdit: (pageId: string, content: string) => void;
  setTranslationMode: (m: TranslationMode) => void;
  setShowComprehensibility: (v: boolean) => void;
  setAutoCheckPages: (v: boolean) => void;
  setComprehensibilityCache: (c: ComprehensibilityCache | null) => void;
  /** Move one surface between new and names in the cached check (free, local). */
  setSurfaceIsName: (surface: string, isName: boolean) => void;
  markAttemptStarted: (key: string) => void;
  clearAttempt: (key: string) => void;
  setLookupHintSeen: () => void;
  setTextScale: (scale: number) => void;
  reset: () => void;
}

const MAX_FAILED_ATTEMPTS = 8;

// The same key the comprehension check's per-mount brake uses: deck + passage.
export const comprehensibilityAttemptKey = (deck: string, passage: string) =>
  `comprehensibility\u0000${deck}\u0000${passage}`;

export const COMPREHENSIBILITY_FAILED_MESSAGE =
  'The comprehension check did not finish last time. It will not run again until you retry.';

export const useReaderStore = create<ReaderStore>()(
  persist(
    (set) => ({
      textId: null,
      pageId: null,
      draft: '',
      target: { kind: 'new' },
      translateArmedFor: null,
      armTranslation: () => set((s) => ({ translateArmedFor: s.textId })),
      translationMode: 'off',
      showComprehensibility: false,
      autoCheckPages: false,
      comprehensibilityCache: null,
      failedAttempts: [],
      lookupHintSeen: false,
      textScale: 1,
      openText: (textId, kind, pageId) =>
        set((st) => ({
          textId,
          pageId,
          showComprehensibility: kind === 'story' ? true : st.showComprehensibility,
          target: { kind: 'new' },
          translateArmedFor: null,
          comprehensibilityCache: null,
          failedAttempts: [],
        })),
      setPage: (pageId) => set({ pageId, comprehensibilityCache: null, failedAttempts: [] }),
      setDraft: (draft) => set({ draft }),
      startPaste: () =>
        set((s) => (s.target.kind === 'new' ? s : { draft: '', target: { kind: 'new' } })),
      startAddPage: (after) =>
        set((s) =>
          s.textId ? { draft: '', target: { kind: 'addPage', textId: s.textId, after } } : s
        ),
      startEdit: (pageId, draft) =>
        set((s) => (s.textId ? { draft, target: { kind: 'edit', textId: s.textId, pageId } } : s)),
      setTranslationMode: (translationMode) =>
        set((s) => ({
          translationMode,
          translateArmedFor: translationMode === 'off' ? null : s.textId,
        })),
      setShowComprehensibility: (showComprehensibility) => set({ showComprehensibility }),
      setAutoCheckPages: (autoCheckPages) => set({ autoCheckPages }),
      setComprehensibilityCache: (comprehensibilityCache) => set({ comprehensibilityCache }),
      setSurfaceIsName: (surface, isName) =>
        set((s) => {
          const cache = s.comprehensibilityCache;
          if (!cache) return s;
          const key = surface.toLowerCase();
          const other = (w: string) => w.toLowerCase() !== key;
          const unknownSurfaces = cache.unknownSurfaces.filter(other);
          const nameSurfaces = cache.nameSurfaces.filter(other);
          const wasUnknown = unknownSurfaces.length !== cache.unknownSurfaces.length;
          const wasName = nameSurfaces.length !== cache.nameSurfaces.length;
          if (isName) {
            if (wasName && !wasUnknown) return s;
            nameSurfaces.push(surface);
            return {
              comprehensibilityCache: {
                ...cache,
                unknownSurfaces,
                nameSurfaces,
                newWords: cache.newWords.filter((n) => other(n.word)),
              },
            };
          }
          if (!wasName) return s;
          return {
            comprehensibilityCache: {
              ...cache,
              unknownSurfaces: [...unknownSurfaces, surface],
              nameSurfaces,
              newWords: [...cache.newWords, { word: surface, gloss: '' }],
            },
          };
        }),
      markAttemptStarted: (key) =>
        set((s) => ({
          failedAttempts: [...s.failedAttempts.filter((k) => k !== key), key].slice(
            -MAX_FAILED_ATTEMPTS
          ),
        })),
      clearAttempt: (key) =>
        set((s) =>
          s.failedAttempts.includes(key)
            ? { failedAttempts: s.failedAttempts.filter((k) => k !== key) }
            : s
        ),
      setLookupHintSeen: () => set((s) => (s.lookupHintSeen ? s : { lookupHintSeen: true })),
      setTextScale: (textScale) => set({ textScale }),
      reset: () =>
        set({
          textId: null,
          pageId: null,
          draft: '',
          target: { kind: 'new' },
          translationMode: 'off',
          showComprehensibility: false,
          comprehensibilityCache: null,
          failedAttempts: [],
        }),
    }),
    {
      name: READER_STORAGE_KEY,
      storage: createJSONStorage(() => sharedStateStorage(true)),
      // v1: the cached check gained `newWords`. A v0 cache gets them from its surfaces, free.
      // v2: `view`/`isReading` moved to the URL (lib/router.ts); the stored ones are dropped.
      // v3: the free-floating `passage` / `currentStory` became the open Text (`textId`, `page`).
      // v4: the cached check gained `nameSurfaces` (none for an older cache).
      // v5: pages have ids: `page` (an index) became `pageId`; `editing` became `target`.
      // v6: translations are saved with each page on the server; the local cache is dropped.
      version: 6,
      migrate: (persisted, version) => {
        const state = persisted as ReaderPersistedState;
        if (version < 1 && state.comprehensibilityCache) {
          const { unknownSurfaces } = state.comprehensibilityCache;
          state.comprehensibilityCache.newWords = unknownSurfaces.map((word) => ({
            word,
            gloss: '',
          }));
        }
        if (version < 2) {
          const legacy = state as ReaderPersistedState & { view?: unknown; isReading?: unknown };
          delete legacy.view;
          delete legacy.isReading;
        }
        if (version < 3) {
          const legacy = state as ReaderPersistedState & {
            passage?: unknown;
            currentStory?: unknown;
          };
          delete legacy.passage;
          delete legacy.currentStory;
          state.textId = null;
          state.draft = '';
        }
        if (version < 4 && state.comprehensibilityCache) {
          state.comprehensibilityCache.nameSurfaces = [];
        }
        if (version < 6) {
          delete (state as ReaderPersistedState & { translationCache?: unknown }).translationCache;
        }
        if (version < 5) {
          const legacy = state as ReaderPersistedState & { page?: unknown; editing?: unknown };
          delete legacy.page;
          delete legacy.editing;
          state.pageId = null;
          state.target = { kind: 'new' };
        }
        return state;
      },
      partialize: (state): ReaderPersistedState => ({
        textId: state.textId,
        pageId: state.pageId,
        draft: state.draft,
        target: state.target,
        translationMode: state.translationMode,
        showComprehensibility: state.showComprehensibility,
        autoCheckPages: state.autoCheckPages,
        comprehensibilityCache: state.comprehensibilityCache,
        failedAttempts: state.failedAttempts,
        lookupHintSeen: state.lookupHintSeen,
        textScale: state.textScale,
      }),
    }
  )
);
