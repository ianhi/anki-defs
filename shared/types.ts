// Message types for chat
export interface Message {
  id: string;
  role: 'user' | 'assistant';
  content: string; // User messages may contain **word** markers for focused words
  timestamp: number;
  cardPreviews?: CardPreview[];
  notFoundNotices?: string[]; // Non-error "no card generated" messages (word had no meaning/equivalent)
  spellingSuggestions?: SpellingSuggestion[]; // "Did you mean" chips for ambiguous misspellings (no card made)
  tokenUsage?: TokenUsage;
  refinements?: string[];
  originalQuery?: string;
  error?: string; // Error message to display in the assistant bubble
}

/** One plausible intended word for an ambiguous misspelling. */
export interface SpellingCandidate {
  word: string; // standard spelling
  meaning: string; // short English gloss
}

/** The input was not a real word and several real words are plausible. Most likely first. */
export interface SpellingSuggestion {
  misspelled: string; // the text exactly as the user typed it
  candidates: SpellingCandidate[]; // 2-3 items
}

// Core card content (what makes up a flashcard)
export interface CardContent {
  word: string;
  definition: string;
  nativeDefinition: string;
  exampleSentence: string;
  sentenceTranslation: string;
}

// Card preview from AI response (includes Anki check results)
export interface CardPreview extends CardContent {
  alreadyExists: boolean; // Whether word already exists in Anki deck
  existingCard?: CardContent; // The existing card's content (for comparison)
  spellingCorrection?: string; // If input was a typo: "বাজারে → বাজার"
  /** Flashcard-length version of a long `exampleSentence` (word still bolded); absent when the sentence is short. */
  shortenedSentence?: string;
  /** English translation of `shortenedSentence`. */
  shortenedTranslation?: string;
  tags?: string[]; // Tags applied when the user adds this card (PDF scout flow)
}

export interface RelemmatizeRequest {
  word: string;
  sentence?: string;
}

export interface RelemmatizeResponse {
  lemma: string;
  definition: string;
}

/** POST /api/chat/shorten: re-make a card's shortened sentence (one paid call per tap). */
export interface ShortenSentenceRequest {
  /** The full original sentence, word bolded. */
  sentence: string;
  word: string;
  /** The shortening being replaced, so the new one differs. */
  previous?: string;
  /** The user's hint, e.g. "keep the part about the key". */
  note?: string;
  deck?: string;
}

export interface ShortenSentenceResponse {
  shortenedSentence: string;
  shortenedTranslation: string;
  usage?: TokenUsage;
}

// Reader passage translation
export const MAX_TRANSLATE_BATCH_SENTENCES: number = limits.input.translateSentences;

export interface TranslatePassageRequest {
  sentences: string[];
  passage?: string;
  language?: string;
}

export interface TranslatePassageResponse {
  translations: string[];
  usage?: TokenUsage;
}

/** A bulk job expected to make more AI calls than this needs the user's confirmation
 *  before it starts. From `shared/data/limits.json` (both backends read the same file). */
export const CONFIRM_ABOVE_CALLS: number = limits.aiBreaker.confirmAboveCalls;

/** Reader limits, from `shared/data/limits.json` (the servers read the same file):
 *  pages one read job may read (one vision call each), pages or photos per add request, and
 *  a recording label's length. */
export const READ_JOB_MAX_PAGES: number = limits.reader.readJobMaxPages;
export const PAGES_PER_ADD_MAX: number = limits.reader.pagesPerAddMax;
export const RECORDING_LABEL_MAX_CHARS: number = limits.reader.recordingLabelMaxChars;

/** Response of a bulk route called with `estimateOnly: true`: no AI call is made. */
export interface PlannedCallsResponse {
  plannedCalls: number;
}

/** HTTP 409 body when a bulk route is called above `CONFIRM_ABOVE_CALLS` without a
 *  sufficient `confirmedCalls`. No AI call was made. */
export interface NeedsConfirmationResponse {
  error: string;
  estimatedCalls: number;
}

// A passage word for the Reader comprehensibility check.
export interface LemmaForm {
  surface: string;
  /** Optional containing sentence — used by the AI for disambiguation. */
  sentence?: string;
}

// --- Graded reader (stories from known vocabulary) ---

export type StoryLength = 80 | 150 | 300;
/** Literal for the type; a client test checks it against `limits.json` `story.lengths`. */
export const STORY_LENGTHS: readonly StoryLength[] = [80, 150, 300];
/** `targetKnownPct` bounds and the target-word count cap, from `shared/data/limits.json`. */
export const STORY_KNOWN_PCT_MIN: number = limits.story.knownPctMin;
export const STORY_KNOWN_PCT_MAX: number = limits.story.knownPctMax;
export const STORY_TARGET_WORDS_MAX: number = limits.input.storyTargetWords;

/** CEFR level: grammar, sentence length and register. Independent of `targetKnownPct`,
 *  which controls only how many unknown words appear. */
export type StoryLevel = 'A1' | 'A2' | 'B1' | 'B2' | 'C1' | 'C2';
/** Literal for the type; a client test checks it against `limits.json` `story.levels`. */
export const STORY_LEVELS: readonly StoryLevel[] = ['A1', 'A2', 'B1', 'B2', 'C1', 'C2'];

/** POST /api/reader/story (SSE). Validated (400) before any AI call. One paid call. */
export interface StoryRequest {
  /** A deck of the language the story is for (its Reader deck). Known words come from every
   *  deck mapped to that language. */
  deck: string;
  lengthWords: StoryLength;
  /** Share of running words the user should already know (70–98). Defaults to the
   *  `storyTargetKnownPct` setting. */
  targetKnownPct?: number;
  /** Defaults to the `storyLevel` setting. An unknown value is a 400. */
  level?: StoryLevel;
  topic?: string;
  /** Words the story must use (at most 10). */
  targetWords?: string[];
}

/** A word the learner has not studied. `gloss` is empty when the model gave none. */
export interface StoryNewWord {
  word: string;
  gloss: string;
}

/**
 * What a Text is. `notes`: pasted and photographed pages the user grows (add, edit, move,
 * delete). `pdf`: the file's pages in fixed order. `story`: generated, read-only. What each
 * allows is `TEXT_KIND_RULES` (shared/data/text-kinds.json, read by the server too).
 */
export type TextKind = keyof typeof textKindRules;

export interface TextKindRules {
  addPages: boolean;
  editPages: boolean;
  movePages: boolean;
  deletePages: boolean;
  /** A page photo can be replaced; the page becomes unread (a retake). */
  retakePhotos: boolean;
  /** An unread page takes an image rendered on the device (a PDF scan page) before reading. */
  scanPages: boolean;
}

export const TEXT_KIND_RULES: Record<TextKind, TextKindRules> = textKindRules;

/** Where a page's content came from. */
export type PageOrigin = 'paste' | 'photo' | 'pdf' | 'story';

/** A story Text's generation options and its glossed new words (`Text.story`). */
export interface TextStory {
  lengthWords: StoryLength;
  targetKnownPct: number;
  level: StoryLevel;
  topic?: string;
  /** The must-use words from the request, so "Try again" on a reopened story keeps them. */
  targetWords?: string[];
  /** Decided by code at generation (studied set, suffix rules, lemma cache); the model only
   *  supplies glosses. The comprehensibility result supersedes it once that check lands. */
  newWords: StoryNewWord[];
}

/** A PDF Text's file (`Text.pdf`). The file is kept on the server when `hasFile`. */
export interface TextPdf {
  fileName: string;
  /** SHA-256 hex of the file: reopening the same file finds its Text. */
  fileHash: string;
  /** False for a scan (under half the pages carry embedded text). */
  textLayer: boolean;
  /** False for a Text migrated from saved pages, until the same file is opened again. */
  hasFile: boolean;
}

/**
 * One page of a Text. `id` is stable (moves keep it; recordings point at it). `content` is
 * null until read (a photo or a scanned PDF page). `revision` goes up whenever the content
 * changes, so a recording can tell it was made before an edit. `hasImage`: the page's photo
 * is kept (`GET .../pages/:pageId/image`).
 */
export interface TextPage {
  id: string;
  content: string | null;
  origin: PageOrigin;
  revision: number;
  hasImage: boolean;
  /** The page's English, saved on the server after its one paid translate call; null until
   *  translated, and again once the page changes. */
  translation: PageTranslation | null;
}

/** `sentences[i]` (as sent to the translator) is translated as `translations[i]`. */
export interface PageTranslation {
  sentences: string[];
  translations: string[];
}

/** Keep a page's English: `revision` is the page's revision that was translated (409 when
 *  the page changed since). */
export interface SavePageTranslationRequest extends PageTranslation {
  revision: number;
}

/** A word looked up (`lookedUp`) or added to Anki (`added`) in a Text. Only upgrades. */
export type WordMarkState = 'lookedUp' | 'added';

export interface WordMark {
  /** Lowercased, as it appears in the text. */
  surface: string;
  state: WordMarkState;
}

/** `self`: my own reading; `native`: a speaker I recorded; `upload`: an audio file;
 *  `tts`: AI speech (made by the server, never uploaded). */
export type RecordingKind = 'self' | 'native' | 'upload' | 'tts';

/** One page a recording covers. `pageRevision` is the page's revision when recorded;
 *  `startMs` is where the page starts in the clip (null until someone marks it). */
export interface RecordingSegment {
  pageId: string;
  pageRevision: number;
  startMs: number | null;
}

/** An audio clip of a Text. It names the pages it covers explicitly (none = not linked);
 *  pages added later are never covered by an older clip. */
export interface Recording {
  id: string;
  kind: RecordingKind;
  label: string;
  mime: string;
  durationMs: number;
  segments: RecordingSegment[];
  createdAt: number;
}

/** A Text without its pages, marks and recordings (`PATCH /api/reader/texts/:id`). */
export interface TextHead {
  id: string;
  /** Language code (e.g. `bn-IN`). A Text names a language, never a deck. */
  language: string;
  title: string;
  kind: TextKind;
  /** The page shown last, so reopening resumes there (null: the first page). */
  lastPageId: string | null;
  createdAt: number;
  updatedAt: number;
  /** Story. */
  titleTranslation?: string;
  story?: TextStory;
  pdf?: TextPdf;
}

/**
 * The Reader's one saved thing (`GET /api/reader/texts/:id`). Every change answers with only
 * what it changed (a page, a mark, a recording); the client patches its one cached copy.
 */
export interface Text extends TextHead {
  /** In reading order. */
  pages: TextPage[];
  /** Per Text: a word marked on one page is marked on every page. */
  marks: WordMark[];
  recordings: Recording[];
}

/** GET /api/reader/texts item: a library row. */
export interface TextSummary {
  id: string;
  language: string;
  title: string;
  kind: TextKind;
  pageCount: number;
  /** Pages with content. */
  readPages: number;
  recordingCount: number;
  /** Story only. */
  level?: StoryLevel;
  createdAt: number;
  updatedAt: number;
}

/** GET /api/reader/texts */
export interface TextsListResponse {
  texts: TextSummary[];
}

/** GET/POST /api/reader/texts(/:id): the whole Text. */
export interface TextResponse {
  text: Text;
}

/** PATCH /api/reader/texts/:id */
export interface TextHeadResponse {
  text: TextHead;
}

/** POST /api/reader/texts as JSON: one pasted page (free). Photos (`kind=notes`,
 *  `language`, `title?`, `image` × n: unread photo pages) and a PDF (`kind=pdf`, `language`,
 *  `file`, `fileName`, `pages`, `textLayer`) are multipart; all free. */
export interface CreatePasteRequest {
  kind: 'notes';
  language: string;
  content: string;
  title?: string;
}

/** PATCH /api/reader/texts/:id. A title names the Text (it stops following its first page). */
export interface UpdateTextRequest {
  title?: string;
  lastPageId?: string | null;
}

/** Where new or moved pages go: after this page id; null = first; omitted = last. */
export type PageAfter = string | null;

/** POST /api/reader/texts/:id/pages as JSON (pasted pages). Photos are multipart `image` × n
 *  with an optional `after` field ('' = first). Free. */
export interface AddPagesRequest {
  contents: string[];
  after?: PageAfter;
}

export interface AddPagesResponse {
  pages: TextPage[];
}

/** PATCH /api/reader/texts/:id/pages/:pageId: edit and/or move. */
export interface UpdatePageRequest {
  content?: string;
  after?: PageAfter;
}

/** PATCH a page, PUT its image. */
export interface PageResponse {
  page: TextPage;
}

/** POST /api/reader/texts/:id/read: read unread photo pages (one paid vision call each).
 *  `pageIds` limits the job to those pages. */
export interface ReadPagesRequest {
  pageIds?: string[];
  estimateOnly?: boolean;
  confirmedCalls?: number;
}

/** POST .../read with `estimateOnly`: no AI call. */
/** POST /api/reader/texts/:id/title-suggestion: one cheap-model call; nothing is saved. */
export interface TitleSuggestionResponse {
  title: string;
  usage?: TokenUsage;
}

/** PUT /api/reader/texts/:id/marks */
export interface PutMarkRequest {
  surface: string;
  state: WordMarkState;
}

export interface MarkResponse {
  mark: WordMark;
}

/** PATCH /api/reader/texts/:id/recordings/:recId. `segments` replaces the list. */
export interface UpdateRecordingRequest {
  label?: string;
  segments?: Array<{ pageId: string; startMs: number | null }>;
}

/** POST .../recordings (multipart `audio`, `kind`, `label?`, `durationMs`, `pageIds` JSON) and
 *  PATCH .../recordings/:recId. */
export interface RecordingResponse {
  recording: Recording;
}

export interface ComprehensibilityRequest {
  forms: LemmaForm[];
  deck?: string;
  /** The user approved the AI-call count a deck index build reported in
   *  `cache_check.indexBuildCalls`; without it a build above
   *  CONFIRM_ABOVE_CALLS calls is skipped. */
  confirmIndexBuild?: boolean;
  /** The user clicked Retry after a failed run: skips only the 30-minute failure backoff of a
   *  small index build. Never bypasses the CONFIRM_ABOVE_CALLS size gate (that needs
   *  `confirmIndexBuild`). */
  retryIndexBuild?: boolean;
  /** A story's `newWords`: only supplies the glosses of the reply's `newWords`. */
  glosses?: StoryNewWord[];
}

export interface ComprehensibilityResponse {
  /** Unique forms checked, not counting `nameSurfaces`. */
  total: number;
  /** `total` minus the new surfaces. */
  knownCount: number;
  /** Surface forms the learner has not studied (and no suffix rule or cached dictionary form
   *  makes known). The Reader highlights these. */
  unknownSurfaces: string[];
  /** Surface forms that are names (flagged by the lemmatizer) or that the learner marked
   *  "Name": neither known nor new, never highlighted, left out of the known share. */
  nameSurfaces: string[];
  /** The same new words by dictionary form (one per word, passage order), glossed from the
   *  request's `glosses` (empty gloss when none). The header count and chips read this. */
  newWords: StoryNewWord[];
  /** Surface → lemma map for client-side cache priming. */
  lemmas: Record<string, string>;
  usage?: TokenUsage;
}

/** PUT /api/reader/names: mark (or unmark) a passage word as a name / not a word to learn,
 *  for the deck's language. Free; no AI call. */
export interface SetNameRequest {
  deck: string;
  surface: string;
  isName: boolean;
}

export interface SetNameResponse {
  surface: string;
  isName: boolean;
}

// --- Platform ---

/** Which backend serves the client: the desktop server, the Anki add-on, or the Android app. */
export type Platform = 'web' | 'anki-addon' | 'android';

/** GET /api/platform */
export interface PlatformResponse {
  platform: Platform;
}

// --- Cost circuit breaker ---

/** Plain-language, actionable payload shown to the user when the AI cost
 *  circuit breaker blocks a request. Built by `AICircuitTripped.to_notice()`. */
export interface CircuitNotice {
  title: string;
  message: string;
  advice: string[];
  severity: 'warning' | 'critical';
  /** Seconds until auto-reset, or null when latched (manual reset required). */
  retryAfter: number | null;
  latched: boolean;
  window: string;
}

export interface CircuitWindowState {
  name: string;
  seconds: number;
  limit: number;
  count: number;
}

/** Allowance for declared bulk jobs ("work plans"), separate from the storm windows. */
export interface CircuitPlanAllowance {
  seconds: number;
  limit: number;
  /** Plan calls made inside the window. */
  used: number;
  /** Calls reserved by plans that are still running. */
  reserved: number;
}

/** Response of `GET /api/ai/circuit`. */
export interface CircuitStatus {
  open: boolean;
  latched: boolean;
  retryAfter: number | null;
  reason: string | null;
  notice: CircuitNotice | null;
  tripCount: number;
  /** AI storm windows; the last one is the latched hourly ceiling and counts plan calls too. */
  windows: CircuitWindowState[];
  plan: CircuitPlanAllowance;
  /** Notice of a bulk job refused in the last two minutes, else null. The breaker is not open. */
  refusal: CircuitNotice | null;
  /** Limits of the separate TTS meter (no live counts). */
  ttsWindows: Array<Omit<CircuitWindowState, 'count'>>;
  /** The TTS hourly character budget (latches when exceeded) and characters spent in the window. */
  ttsChars: { seconds: number; limit: number; used: number };
}

// --- Usage dashboard ---

export interface UsageBucket {
  bucketStart: number;
  requestCount: number;
  inputTokens: number;
  /** Part of inputTokens served from the provider's prompt cache. */
  cachedInputTokens: number;
  outputTokens: number;
  cost: number;
  /** Calls in the bucket with no known price (their cost is not in `cost`). */
  unpricedCount: number;
}

export interface UsageBreakdownRow {
  /** Which meter the row belongs to: AI completions or TTS synthesis. */
  meter: 'ai' | 'tts';
  provider: string;
  model: string;
  requestCount: number;
  inputTokens: number;
  /** Part of inputTokens served from the provider's prompt cache. */
  cachedInputTokens: number;
  outputTokens: number;
  cost: number;
  unpricedCount: number;
}

export type UsageRange = 'hour' | 'day' | 'week' | 'month';

/** Response of `GET /api/usage/series`. */
export interface UsageSeriesResponse {
  range: UsageRange;
  bucketMs: number;
  windowMs: number;
  nowMs: number;
  series: UsageBucket[];
  breakdown: UsageBreakdownRow[];
  totals: {
    requestCount: number;
    inputTokens: number;
    cachedInputTokens: number;
    outputTokens: number;
    cost: number;
    unpricedCount: number;
  };
}

// Session card types (synced between devices via server)
export interface SessionCard extends CardContent {
  id: string;
  createdAt: number;
  noteId: number;
  deckName: string;
  modelName: string;
}

export interface PendingCard extends CardContent {
  id: string;
  createdAt: number;
  deckName: string;
  modelName: string;
}

export interface SessionState {
  cards: SessionCard[];
  pendingQueue: PendingCard[];
}

// Template health types
export interface TemplateContent {
  front: string;
  back: string;
}

export interface StaleTemplate {
  name: string;
  currentVersion: number | null;
  current: TemplateContent;
  proposed: TemplateContent;
}

export interface NoteTypeIssue {
  modelName: string;
  cardType: string;
  latestVersion: number;
  missingFields: string[];
  staleTemplates: StaleTemplate[];
  cssOutdated: boolean;
  currentCss?: string;
  proposedCss?: string;
}

// Anki types
export interface AnkiNote {
  noteId: number;
  modelName: string;
  tags: string[];
  fields: Record<string, { value: string; order: number }>;
}

// Settings types
export type CardType = 'vocab' | 'cloze' | 'mcCloze';

// One language the user studies ("Languages I study"). Ordered in Settings.languages;
// languages[0] is the primary. TTS provider, voices and locale all live here.
export interface LanguageEntry {
  /** BCP-47 code, e.g. 'bn-IN'. File-backed (shared/languages) or custom. */
  code: string;
  /** Display name; required only when `custom`. */
  name?: string;
  /** True = no shared/languages file; generic prompts. */
  custom?: boolean;
  /**
   * Locale override, hyphen form ('es-US'). Effective locale =
   * ttsLocale ?? languageFile.ttsLocale ?? code. Drives Anki's {{tts}} tag and voice lists.
   */
  ttsLocale?: string;
  /** Where cards made in Chat go. Choosing a deck maps it to this language (`deckLanguages`). */
  chatDeck?: string;
  /** Where every Reader card goes (tapped word, photo, PDF, story). Unset = `chatDeck`. */
  readerDeck?: string;
  tts: {
    /** null = browser voice only. What this language uses is exactly this (no runtime fallback). */
    provider: TtsProviderId | null;
    /** All belong to the provider's configured model; [] = model default voice. */
    voices: string[];
  };
}

// Per-card-template gates for the vocab note type. Populating only the
// matching EnableXxx field on a note tells Anki which of the 3 vocab card
// templates (Recognition / Production / Listening) to generate from it.
export interface VocabCardTemplates {
  recognition: boolean;
  production: boolean;
  listening: boolean;
}

export interface Settings {
  openRouterApiKey: string;
  openRouterModel: string;
  // Model for photo / cloze-transcribe (image input). Must have the registry's `vision`
  // capability; the server answers 400 otherwise.
  openRouterVisionModel: string;
  showTransliteration: boolean;
  leftHanded: boolean;
  /** The language the header has selected (a `languages[].code`); `''` or an unlisted code
   *  means the first language. Decks come from that language's `chatDeck` / `readerDeck`. */
  activeLanguage: string;
  ankiConnectUrl: string;
  translationPrefix: string;
  autoDetectEnglish: boolean;
  // Comprehensibility: lemmatize the *deck's* headwords via AI so an inflected
  // card (e.g. `বাজারে`) matches a passage's lemma (`বাজার`). OFF by default —
  // for decks that already store dictionary forms this is a redundant one-time
  // AI cost (each word maps to itself). Passage words are lemmatized regardless;
  // this only governs the deck side. Enable for decks with inflected headwords.
  aiDeckLemmatization: boolean;
  // Graded reader: share of a generated story's words the user should already know (70–98).
  storyTargetKnownPct: number;
  // Graded reader: default CEFR level of a generated story.
  storyLevel: StoryLevel;
  // Per-deck language settings
  deckLanguages: Record<string, string>; // Deck name -> language code (a languages[].code)
  // "Languages I study": the root of per-language settings (locale, TTS provider, voices).
  // The server appends any deckLanguages value missing here on save.
  languages: LanguageEntry[];
  // Card type defaults
  defaultCardTypes: CardType[];
  vocabCardTemplates: VocabCardTemplates;
  // Note type prefix used when auto-creating language-specific note types
  // (e.g. `${noteTypePrefix}-es-MX`, `${noteTypePrefix}-es-MX-cloze`)
  noteTypePrefix: string;
  // Embedded TTS audio: master toggle for generating MP3 audio at card creation time.
  ttsEnabled: boolean;
  // Provider given to a newly added language ('' = none). Not a runtime fallback: what a
  // language uses is exactly its `languages[].tts.provider`.
  ttsDefaultProvider: TtsProviderId | '';
  // Server-computed (read-only, never sent back): what TTS will actually do per
  // language (keyed by languages[].code), from the same resolution synthesis uses.
  // Present on GET/PUT /api/settings.
  _ttsEffective?: Record<string, TtsEffective>;
  // Server-owned settings schema version (never sent back).
  _settingsSchema?: number;
  // Non-secret per-provider config blob (one model/config per provider), keyed by provider id. Each provider
  // declares its own schema via `/api/tts/providers`.
  ttsProviderConfig: Partial<Record<TtsProviderId, Record<string, unknown>>>;
  // Provider-specific API keys (kept top-level so they round-trip through the
  // existing keyring path). Empty when the provider isn't configured.
  kurdishttsApiKey: string;
  // Google Cloud Text-to-Speech key (Cloud TTS API enabled on its project). Separate from
  // the AI transport: OpenRouter is the only AI provider.
  ttsGoogleApiKey: string;
  onboardingComplete: boolean;
}

// Model registry. Source of truth: shared/data/models.json (also read by the
// Python backends). Pricing is USD per million tokens; `null` means unpriced.
import modelRegistry from './data/models.json' with { type: 'json' };
import textKindRules from './data/text-kinds.json' with { type: 'json' };
import limits from './data/limits.json' with { type: 'json' };
import defaultSettings from './defaults/settings.json' with { type: 'json' };

export type ModelCapability = 'text' | 'json' | 'vision';

export interface ModelInfo {
  id: string;
  name: string;
  capabilities: ModelCapability[];
  maxOutputTokens: number;
  pricing: { input: number; output: number } | null;
}

export const MODEL_REGISTRY = modelRegistry.models as ModelInfo[];

/** GET /api/models/prices: USD per million tokens, OpenRouter's current list price where the
 *  server has one (refreshed hourly), else the registry's. `updatedAt`: unix seconds or null. */
export interface ModelPricesResponse {
  prices: Record<string, { input: number; output: number }>;
  updatedAt: number | null;
}
export const DEFAULT_TEXT_MODEL: string = modelRegistry.defaults.text;
export const DEFAULT_VISION_MODEL: string = modelRegistry.defaults.vision;

// Single source of defaults: shared/defaults/settings.json (also read by the Python backends).
// The JSON's literal types are wider than Settings (e.g. `[]`, string unions), hence the cast.
export const DEFAULT_SETTINGS = defaultSettings as unknown as Settings;

// TTS provider ids — keep in sync with `TtsProviderId` in
// python-server/anki_defs/services/tts_providers/base.py.
export type TtsProviderId = 'google' | 'mms' | 'kurdishtts' | 'openrouter';

// What TTS will do for one language (server-computed, see Settings._ttsEffective).
export interface TtsEffective {
  /** Provider that will synthesize, or null = browser voice only. */
  provider: TtsProviderId | null;
  providerName: string | null;
  /** USD per input character for what the provider will use now; null when it has no price table. */
  pricePerChar: number | null;
  /** Size of the voice pool for this language (0 = provider default voice). */
  voiceCount: number;
  /** Why no provider will synthesize (no key, unsupported language, none chosen), when provider is null. */
  reason?: string | null;
  /** Where the provider came from; with per-language providers this is 'language' or null. */
  source: 'language' | 'default' | null;
  /** TTS locale voice pools are keyed by (e.g. 'es-US' for es-MX). */
  locale: string;
  /** Short fixed sentence in this language for the voice preview, if the language file has one. */
  sample: string | null;
}

// Header usage totals (GET /api/session/usage). AI and TTS together.
export interface UsageTotals {
  totalInputTokens: number;
  /** Part of totalInputTokens served from the provider's prompt cache. */
  totalCachedInputTokens: number;
  totalOutputTokens: number;
  totalCost: number;
  requestCount: number;
  unpricedCount: number;
}

export interface UsageSummary {
  /** Since local midnight on the server. */
  today: UsageTotals;
  /** Since the last reset. */
  lifetime: UsageTotals;
}

// Voice listing returned by GET /api/tts/voices?provider=&locale= — drives
// the Settings voice-picker checkboxes. Providers without a discovery
// endpoint return [] and the UI falls back to a plain text input.
export interface TtsVoiceInfo {
  id: string;
  displayName: string;
  /** True for the configured model's default voice (OpenRouter). */
  isDefault?: boolean;
  gender?: 'female' | 'male' | 'neutral' | null;
  category: string; // e.g. "Chirp3 HD", "Neural2", "WaveNet"
}

// Model options per provider
export interface ModelOption {
  value: string;
  label: string;
}

/** Registry models offering `capability`, as dropdown options. */
export function modelOptions(capability: ModelCapability): ModelOption[] {
  return MODEL_REGISTRY.filter((m) => m.capabilities.includes(capability)).map((m) => ({
    value: m.id,
    label: m.name,
  }));
}

export const OPENROUTER_MODELS: ModelOption[] = modelOptions('text');

// Pricing per million tokens (input/output) in USD, derived from the registry.
export const MODEL_PRICING: Record<string, { input: number; output: number }> = Object.fromEntries(
  MODEL_REGISTRY.flatMap((m) => (m.pricing ? [[m.id, m.pricing] as const] : []))
);

/** USD cost of a call: the server-reported cost when present, else registry pricing (0 if unknown). */
export function computeCost(usage: TokenUsage): number {
  if (typeof usage.cost === 'number') return usage.cost;
  const pricing = MODEL_PRICING[usage.model || ''];
  if (!pricing) return 0;
  return (usage.inputTokens * pricing.input + usage.outputTokens * pricing.output) / 1_000_000;
}

// Photo-to-flashcards types
export interface VocabPair {
  word: string;
  definition: string;
  alreadyExists?: boolean;
  existingDefinition?: string;
}

export interface PhotoExtractResponse {
  pairs: VocabPair[];
  usage?: TokenUsage;
}

// PDF-to-flashcards types
//
// Pipeline: client parses the PDF with pdfjs and produces a list of PdfSection
// (structural). The server scout pass classifies each section and links related
// ones, producing ScoutedSection (semantic). The user reviews scouted sections,
// then extract runs per section using the prompt matched by contentType.
export type PdfContentType = 'vocab' | 'passage' | 'glossary' | 'exercise' | 'prose';

export interface PdfFontProfile {
  sizePt: number; // median font size of body text
  bold: boolean;
  indentPt: number; // median left indent
  columns: 1 | 2 | 3;
}

export interface PdfSection {
  id: string;
  heading: string;
  pageStart: number; // 1-indexed
  pageEnd: number;
  bodySnippet: string; // first ~10 lines, enough for scout to classify
  fontProfile: PdfFontProfile;
}

export interface ScoutedSection extends PdfSection {
  contentType: PdfContentType;
  suggestedTags: string[]; // kebab-case, no `pdf:` source tag (added separately)
  worthExtracting: boolean;
  confidence: number; // 0..1
  relatedTo: string[]; // ids of paired sections (passage↔glossary, etc.)
}

// Chapter-level outline entry — groups sections for the chapter picker UI.
// For PDFs with embedded bookmarks, chapters are the numbered chapter nodes.
// For heading-heuristic PDFs, chapters are top-level headings.
export interface PdfChapter {
  id: string;
  title: string;
  pageStart: number; // 1-indexed
  pageEnd: number;
  sectionIds: string[]; // ids of PdfSections within this chapter
}

export interface PdfScoutRequest {
  sections: PdfSection[];
  deck?: string; // for language resolution
}

export interface PdfScoutResponse {
  sections: ScoutedSection[];
  usage?: TokenUsage;
}

// Extract request — primary section plus text for any sections it links to.
// The client resolves relatedTo → supportingSections before calling.
export interface PdfExtractRequest {
  primary: {
    id: string;
    contentType: PdfContentType;
    heading: string;
    text: string;
  };
  supporting: Array<{
    id: string;
    contentType: PdfContentType;
    heading: string;
    text: string;
  }>;
  tags: string[]; // merged tags applied to every card from this extract
  deck?: string;
  /** Return `PlannedCallsResponse` instead of streaming; makes no AI call. */
  estimateOnly?: boolean;
  /** The AI-call count the user agreed to. Required (>= the server's own estimate) when
   *  that estimate exceeds `CONFIRM_ABOVE_CALLS`; otherwise HTTP 409 `NeedsConfirmationResponse`. */
  confirmedCalls?: number;
}

// Photo-to-cloze types. Two-stage pipeline:
//   1. transcribe (vision): image -> structured plain-text transcription
//   2. extract (text): transcription -> ClozeItem[]
// The transcription is shown to the user for review/edit between stages.
export interface PhotoClozeTranscribeResponse {
  transcription: string;
  usage?: TokenUsage;
}

export type ClozeBlankCategory =
  | 'verb'
  | 'noun'
  | 'preposition'
  | 'article'
  | 'pronoun'
  | 'conjunction'
  | 'other';

export interface ClozeBlank {
  answer: string;
  // Rendered in Anki as {{cN::answer::hint}} when non-null.
  hint: string | null;
  category: ClozeBlankCategory;
}

export interface ClozeItem {
  itemNumber: number | null;
  // Blanks marked `__1__`, `__2__`, ... in the order they appear.
  sentence: string;
  blanks: ClozeBlank[];
  translation: string;
  confidence: 'high' | 'low';
  contextPreamble: string | null;
}

export interface PhotoClozeExtractResponse {
  items: ClozeItem[];
  unsupported?: string[];
  usage?: TokenUsage;
}

// Domain payload for creating a note. The server resolves the deck's
// language, ensures the right note type exists, and builds the field map.
// The client never deals with model names or field mapping directly.
export interface CreateNoteRequest {
  deck: string;
  cardType: CardType;
  word: string;
  definition: string;
  nativeDefinition: string;
  example: string;
  translation: string;
  // Vocab cards only — overrides the global vocabCardTemplates default for this note.
  vocabTemplates?: VocabCardTemplates;
  tags?: string[];
  // Set to true after the user approves a note-type migration (adding missing
  // fields). Without this flag the server returns 409 when migration is needed.
  approveMigration?: boolean;
}

// Token usage tracking
export interface TokenUsage {
  inputTokens: number;
  /** Part of inputTokens served from the provider's prompt cache. */
  cachedInputTokens?: number;
  outputTokens: number;
  provider: string;
  model?: string;
  /** USD cost computed server-side; null when the model is unpriced. Absent on older payloads. */
  cost?: number | null;
  /** False when the model has no pricing data and the provider reported no cost (cost is null, not $0). */
  priced?: boolean;
}

// GET/POST /api/auth/token (loopback peers only)
export interface ApiTokenResponse {
  token: string;
}

// SSE event types live in ./events (one `ServerEvent` union + per-route subsets).
export * from './events';
