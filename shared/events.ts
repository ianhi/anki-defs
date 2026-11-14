// Server-sent events: the ONE declaration of every event the backends stream.
//
// Every SSE route emits a subset of `ServerEvent` (`sse_event(...)` in
// python-server/anki_defs/services/routes/). Per-route subsets are named
// below; client stream handlers `switch` on `event.type` over their route's
// subset and end with `assertNever`, so adding an event here fails the
// typecheck until every handler deals with it.
//
// Re-exported from `types.ts`, so import from 'shared'.

import type {
  CardPreview,
  CircuitNotice,
  ComprehensibilityResponse,
  SpellingSuggestion,
  TextWithPages,
  TokenUsage,
} from './types';

export type CardPreviewEvent = { type: 'card_preview'; data: CardPreview };
export type TextEvent = { type: 'text'; data: string };
export type UsageEvent = { type: 'usage'; data: TokenUsage };
export type DoneEvent = { type: 'done'; data: null };
/** The payload of a `not_found` event. `spellingSuggestion` is present when the model
 *  returned `spellingCandidates` (ambiguous misspelling): the client shows them as
 *  tappable "did you mean" chips and `message` is only the lead-in text. */
export interface NotFoundData {
  word: string;
  message: string;
  spellingSuggestion?: SpellingSuggestion;
}
/** chat/stream: the model set `meaningFound: false`; shown instead of a card, not an error. */
export type NotFoundEvent = { type: 'not_found'; data: NotFoundData };
export type ErrorEvent = { type: 'error'; data: string };
/** The AI cost circuit breaker blocked a request. Emitted by `sse_stream` for
 *  every stream route; carries `AICircuitTripped.to_notice()`. Terminal. */
export type CircuitOpenEvent = { type: 'circuit_open'; data: CircuitNotice };
/** pdf/extract: a section's content type is not extractable. Informational. */
export type SkippedEvent = { type: 'skipped'; data: string };
export type CacheCheckEvent = {
  type: 'cache_check';
  data: {
    total: number;
    cacheKnown: number;
    needingAi: number;
    /** True if the deck's persisted lemma index is incomplete — the
     *  user's known% may be undercounted. */
    lemmaIndexDegraded: boolean;
    /** Present only when a deck index build was skipped awaiting the user's
     *  confirmation: the number of AI calls it would make. Re-send the request
     *  with `confirmIndexBuild: true` to run it. */
    indexBuildCalls?: number;
  };
};
/** comprehensibility only: `done` carries the result instead of null. */
export type ComprehensibilityDoneEvent = { type: 'done'; data: ComprehensibilityResponse };

/** Every event any stream route can send. */
export type ServerEvent =
  | CardPreviewEvent
  | TextEvent
  | UsageEvent
  | DoneEvent
  | ErrorEvent
  | CircuitOpenEvent
  | NotFoundEvent
  | SkippedEvent
  | CacheCheckEvent
  | ComprehensibilityDoneEvent
  | PageReadEvent;

// --- Per-route subsets ---

/** POST /api/chat/stream */
export type ChatStreamEvent =
  | NotFoundEvent
  | CardPreviewEvent
  | TextEvent
  | UsageEvent
  | DoneEvent
  | ErrorEvent
  | CircuitOpenEvent;

/** POST /api/photo/generate */
export type PhotoGenerateEvent =
  | CardPreviewEvent
  | UsageEvent
  | DoneEvent
  | ErrorEvent
  | CircuitOpenEvent;

/** POST /api/pdf/extract */
export type PdfExtractEvent =
  | CardPreviewEvent
  | UsageEvent
  | DoneEvent
  | ErrorEvent
  | SkippedEvent
  | CircuitOpenEvent;

/** POST /api/anki/comprehensibility */
export type ComprehensibilityEvent =
  | CacheCheckEvent
  | ComprehensibilityDoneEvent
  | ErrorEvent
  | CircuitOpenEvent;

export type StoryEvent = { type: 'story'; data: TextWithPages };

/** transcribe-all: one page finished; `content` is null when the image had no text. */
export type PageReadEvent = {
  type: 'page_read';
  data: { index: number; content: string | null };
};

/** POST /api/reader/texts/:id/transcribe-all */
export type TranscribeAllEvent =
  | PageReadEvent
  | UsageEvent
  | DoneEvent
  | ErrorEvent
  | CircuitOpenEvent;

/** POST /api/reader/story */
export type StoryStreamEvent = StoryEvent | UsageEvent | ErrorEvent | CircuitOpenEvent | DoneEvent;

/** Exhaustiveness guard: put in the `default:` of a `switch (event.type)`. */
export function assertNever(value: never): never {
  throw new Error(`Unhandled server event: ${JSON.stringify(value)}`);
}
