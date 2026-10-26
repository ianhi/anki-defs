import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import type { Story, StoryNewWord } from 'shared';
import { READER_STORAGE_KEY } from '@/lib/storage-keys';

/** Which Reader screen is showing while not reading: the home (three options) or one option. */
export type ReaderView = 'home' | 'paste' | 'photo' | 'story';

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
  passage: string;
  isReading: boolean;
  view: ReaderView;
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
  /** The generated story being read (null for a pasted passage). Cleared by any manual edit. */
  currentStory: Story | null;
  /** The "tap a word" hint shows above the passage until the first lookup ever; not reset. */
  lookupHintSeen: boolean;
  /** Reading text size (1 = 16px base), set by pinching the passage; not reset. */
  textScale: number;
}

interface ReaderStore extends ReaderPersistedState {
  setPassage: (p: string) => void;
  /** Put a generated story in the reader: passage, reading view and highlight-unknown on. */
  loadStory: (story: Story) => void;
  setIsReading: (r: boolean) => void;
  setView: (v: ReaderView) => void;
  /** Photo transcription landed: put the text in the passage and open it for review. */
  loadTranscription: (text: string) => void;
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

const DEFAULT_TEST_PASSAGE =
  'চর্যাপদ বাংলা ভাষার প্রাচীনতম কাব্য তথা সাহিত্য নিদর্শন। নব্য ভারতীয় আর্যভাষারও প্রাচীনতম রচনা এটি। খ্রিস্টীয় দশম থেকে দ্বাদশ শতাব্দীর মধ্যবর্তী সময়ে রচিত এই গীতিপদাবলির রচয়িতারা ছিলেন সহজিয়া বৌদ্ধ সিদ্ধাচার্যগণ। চর্যার রচনার সঠিক সময়কাল নিয়ে ইতিহাস গবেষকদের মধ্যে মতবিরোধ আছে। বৌদ্ধ ধর্মের গূঢ় অর্থ সাংকেতিক রূপের আশ্রয়ে ব্যাখ্যার উদ্দেশ্যেই তাঁরা পদগুলি রচনা করেছিলেন। বাংলা সাধন সংগীতের শাখাটির সূত্রপাতও এই চর্যাপদ থেকেই হয়। এই বিবেচনায় এটি ধর্মগ্রন্থজাতীয় রচনা। একই সঙ্গে সমকালীন বাংলার সামাজিক ও প্রাকৃতিক চিত্রাবলি এই পদগুলিতে উজ্জ্বল। এর সাহিত্যগুণ আজও চিত্তাকর্ষক।';

export const useReaderStore = create<ReaderStore>()(
  persist(
    (set) => ({
      passage: DEFAULT_TEST_PASSAGE,
      isReading: false,
      view: 'home',
      translationMode: 'off',
      translationCache: null,
      showComprehensibility: false,
      comprehensibilityCache: null,
      failedAttempts: [],
      currentStory: null,
      lookupHintSeen: false,
      textScale: 1,
      setPassage: (passage) =>
        set({
          passage,
          currentStory: null,
          translationCache: null,
          comprehensibilityCache: null,
          failedAttempts: [],
        }),
      loadStory: (story) =>
        set({
          passage: story.paragraphs.join('\n\n'),
          currentStory: story,
          isReading: true,
          showComprehensibility: true,
          translationCache: null,
          comprehensibilityCache: null,
          failedAttempts: [],
        }),
      setIsReading: (isReading) => set({ isReading }),
      setView: (view) => set({ view }),
      loadTranscription: (text) =>
        set({
          passage: text,
          view: 'paste',
          currentStory: null,
          translationCache: null,
          comprehensibilityCache: null,
          failedAttempts: [],
        }),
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
          passage: '',
          isReading: false,
          view: 'home',
          translationMode: 'off',
          translationCache: null,
          showComprehensibility: false,
          comprehensibilityCache: null,
          failedAttempts: [],
          currentStory: null,
        }),
    }),
    {
      name: READER_STORAGE_KEY,
      // v1: the cached check gained `newWords`. A v0 cache gets them from its surfaces, free.
      version: 1,
      migrate: (persisted, version) => {
        const state = persisted as ReaderPersistedState;
        if (version < 1 && state.comprehensibilityCache) {
          const { unknownSurfaces } = state.comprehensibilityCache;
          state.comprehensibilityCache.newWords = unknownSurfaces.map((word) => ({
            word,
            gloss: '',
          }));
        }
        return state;
      },
      partialize: (state): ReaderPersistedState => ({
        passage: state.passage,
        isReading: state.isReading,
        view: state.view,
        translationMode: state.translationMode,
        translationCache: state.translationCache,
        showComprehensibility: state.showComprehensibility,
        comprehensibilityCache: state.comprehensibilityCache,
        failedAttempts: state.failedAttempts,
        currentStory: state.currentStory,
        lookupHintSeen: state.lookupHintSeen,
        textScale: state.textScale,
      }),
    }
  )
);
