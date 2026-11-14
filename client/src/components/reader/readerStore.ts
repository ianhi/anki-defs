import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import type { StoryNewWord, TextSource } from 'shared';
import { READER_STORAGE_KEY } from '@/lib/storage-keys';

/** A Reader screen other than reading: the home (four options) or one option (lib/router.ts). */
export type ReaderView = 'home' | 'paste' | 'photo' | 'pdf' | 'story';

/**
 * How the English shows: not at all, under each sentence, under each sentence but concealed
 * until pressed and held (self-test), or in a parallel column.
 */
export type TranslationMode = 'off' | 'inline' | 'hidden' | 'parallel';

interface TranslationCache {
  passage: string;
  language: string;
  sentenceTexts: string[];
  translations: string[];
}

export interface ComprehensibilityCache {
  passage: string;
  deck: string;
  total: number;
  knownCount: number;
  unknownSurfaces: string[];
  /** The new words by dictionary form, glossed; the header count and chips read this. */
  newWords: StoryNewWord[];
}

interface ReaderPersistedState {
  /** The open Text (its pages come from the server) and the page shown (0-based). */
  textId: string | null;
  page: number;
  /** The "Paste text" box; `editing` when it holds the open pasted/photographed text's page. */
  draft: string;
  editing: boolean;
  translationMode: TranslationMode;
  translationCache: TranslationCache | null;
  showComprehensibility: boolean;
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
  /** Open a Text at a page (the caller navigates). A story turns highlight-unknown on. */
  openText: (id: string, source: TextSource, page: number) => void;
  /** Show another page of the open Text. */
  setPage: (page: number) => void;
  setDraft: (draft: string) => void;
  /** Start the Paste screen on a new text (a draft left there stays). */
  startPaste: () => void;
  /** Start the Paste screen on the open text's content. */
  startEdit: (content: string) => void;
  setTranslationMode: (m: TranslationMode) => void;
  setTranslationCache: (c: TranslationCache | null) => void;
  setShowComprehensibility: (v: boolean) => void;
  setComprehensibilityCache: (c: ComprehensibilityCache | null) => void;
  markAttemptStarted: (key: string) => void;
  clearAttempt: (key: string) => void;
  setLookupHintSeen: () => void;
  setTextScale: (scale: number) => void;
  reset: () => void;
}

const MAX_FAILED_ATTEMPTS = 8;

// Same keys the per-mount brakes use: result + passage + deck/language.
export const translationAttemptKey = (language: string, passage: string) =>
  `translate\u0000${language}\u0000${passage}`;
export const comprehensibilityAttemptKey = (deck: string, passage: string) =>
  `comprehensibility\u0000${deck}\u0000${passage}`;

export const TRANSLATION_FAILED_MESSAGE =
  'Translation did not finish last time. It will not run again until you retry.';
export const COMPREHENSIBILITY_FAILED_MESSAGE =
  'The comprehension check did not finish last time. It will not run again until you retry.';

export const useReaderStore = create<ReaderStore>()(
  persist(
    (set) => ({
      textId: null,
      page: 0,
      draft: '',
      editing: false,
      translationMode: 'off',
      translationCache: null,
      showComprehensibility: false,
      comprehensibilityCache: null,
      failedAttempts: [],
      lookupHintSeen: false,
      textScale: 1,
      openText: (textId, source, page) =>
        set((st) => ({
          textId,
          page,
          showComprehensibility: source === 'story' ? true : st.showComprehensibility,
          editing: false,
          translationCache: null,
          comprehensibilityCache: null,
          failedAttempts: [],
        })),
      setPage: (page) =>
        set({ page, translationCache: null, comprehensibilityCache: null, failedAttempts: [] }),
      setDraft: (draft) => set({ draft }),
      startPaste: () => set((s) => (s.editing ? { draft: '', editing: false } : s)),
      startEdit: (draft) => set({ draft, editing: true }),
      setTranslationMode: (translationMode) => set({ translationMode }),
      setTranslationCache: (translationCache) => set({ translationCache }),
      setShowComprehensibility: (showComprehensibility) => set({ showComprehensibility }),
      setComprehensibilityCache: (comprehensibilityCache) => set({ comprehensibilityCache }),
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
          page: 0,
          draft: '',
          editing: false,
          translationMode: 'off',
          translationCache: null,
          showComprehensibility: false,
          comprehensibilityCache: null,
          failedAttempts: [],
        }),
    }),
    {
      name: READER_STORAGE_KEY,
      // v1: the cached check gained `newWords`. A v0 cache gets them from its surfaces, free.
      // v2: `view`/`isReading` moved to the URL (lib/router.ts); the stored ones are dropped.
      // v3: the free-floating `passage` / `currentStory` became the open Text (`textId`, `page`).
      version: 3,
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
          state.page = 0;
          state.draft = '';
          state.editing = false;
        }
        return state;
      },
      partialize: (state): ReaderPersistedState => ({
        textId: state.textId,
        page: state.page,
        draft: state.draft,
        editing: state.editing,
        translationMode: state.translationMode,
        translationCache: state.translationCache,
        showComprehensibility: state.showComprehensibility,
        comprehensibilityCache: state.comprehensibilityCache,
        failedAttempts: state.failedAttempts,
        lookupHintSeen: state.lookupHintSeen,
        textScale: state.textScale,
      }),
    }
  )
);
