import { Fragment, memo, useEffect, useMemo, useRef, useState } from 'react';
import type {
  CSSProperties,
  KeyboardEvent,
  MouseEvent,
  PointerEvent,
  ReactNode,
  TouchEvent,
} from 'react';
import { Loader2 } from 'lucide-react';
import { cn } from '@/lib/utils';
import { useSessionCards } from '@/hooks/useSessionCards';
import type { TokenizeResult } from '@/lib/tokenize';
import type { WordMarkState } from 'shared';
import { useReaderStore, type TranslationMode } from './readerStore';

type ParallelSide = 'source' | 'translation';

interface TokenizedViewProps {
  passage: string;
  tokenized: TokenizeResult;
  activeTokenStart: number | null;
  onTokenTap: (tokenStart: number) => void;
}

interface TokenProps {
  text: string;
  tokenStart: number;
  isActive: boolean;
  isAdded: boolean;
  isLookedUp: boolean;
  isUnknown: boolean;
  onTokenTap: (tokenStart: number) => void;
}

/** One marker per word, the first that applies (the legend in ReaderControls shows them).
 *  Added (this Text's mark or a card this session) and looked up win over "new": the
 *  comprehension check still counts the word as new until it is studied. */
export const MARKER_CLASSES = {
  added: 'underline decoration-dotted decoration-green-600/70 underline-offset-4',
  lookedUp: 'underline decoration-solid decoration-sky-500/70 underline-offset-4',
  unknown: 'underline decoration-wavy decoration-red-500/60 underline-offset-4',
} as const;

function tokenMarkerClass(
  isActive: boolean,
  isAdded: boolean,
  isLookedUp: boolean,
  isUnknown: boolean
): string {
  if (isActive) return '';
  if (isAdded) return MARKER_CLASSES.added;
  if (isLookedUp) return MARKER_CLASSES.lookedUp;
  if (isUnknown) return MARKER_CLASSES.unknown;
  return '';
}

const Token = memo(function Token({
  text,
  tokenStart,
  isActive,
  isAdded,
  isLookedUp,
  isUnknown,
  onTokenTap,
}: TokenProps) {
  return (
    <span
      role="button"
      tabIndex={0}
      onClick={() => onTokenTap(tokenStart)}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          onTokenTap(tokenStart);
        }
      }}
      className={cn(
        // Vertical padding widens the tap target without changing the line height.
        'reader-token rounded px-0.5 py-1 transition-colors cursor-pointer',
        'hover:bg-yellow-100 dark:hover:bg-yellow-500/20',
        'focus:outline-none focus-visible:ring-2 focus-visible:ring-ring',
        isActive && 'bg-yellow-200 dark:bg-yellow-500/30',
        tokenMarkerClass(isActive, isAdded, isLookedUp, isUnknown)
      )}
    >
      {text}
    </span>
  );
});

interface SentenceViewProps extends TokenizedViewProps {
  translationMode: TranslationMode;
  translations: string[] | null;
  isTranslating: boolean;
  unknownSurfaceSet: Set<string> | null;
  /** This Text's word marks by lowercased surface. */
  marks: Map<string, WordMarkState>;
  /** Further words shown as active (the popup's words chosen for one lookup). */
  chosenTokenStarts?: ReadonlySet<number>;
}

export function SentenceView({
  passage,
  tokenized,
  activeTokenStart,
  onTokenTap,
  translationMode,
  translations,
  isTranslating,
  unknownSurfaceSet,
  marks,
  chosenTokenStarts,
}: SentenceViewProps) {
  const sessionCards = useSessionCards();
  const addedWords = useMemo(
    () => sessionCards.getWordsByLemma(),
    [sessionCards.cards, sessionCards.pendingQueue] // eslint-disable-line react-hooks/exhaustive-deps
  );

  const active = useMemo(() => {
    const set = new Set(chosenTokenStarts);
    if (activeTokenStart !== null) set.add(activeTokenStart);
    return set;
  }, [chosenTokenStarts, activeTokenStart]);

  if (tokenized.sentences.length === 0) return null;
  return (
    <PinchTextSize>
      {translationMode === 'parallel' ? (
        <ParallelView
          passage={passage}
          sentences={tokenized.sentences}
          active={active}
          addedWords={addedWords}
          onTokenTap={onTokenTap}
          translations={translations}
          isTranslating={isTranslating}
          unknownSurfaceSet={unknownSurfaceSet}
          marks={marks}
        />
      ) : (
        <SentenceList
          passage={passage}
          sentences={tokenized.sentences}
          active={active}
          addedWords={addedWords}
          onTokenTap={onTokenTap}
          translations={translations}
          isTranslating={isTranslating}
          unknownSurfaceSet={unknownSurfaceSet}
          marks={marks}
          concealed={translationMode === 'hidden'}
          showTranslation={translationMode !== 'off'}
        />
      )}
    </PinchTextSize>
  );
}

interface SentenceListProps extends ParallelViewProps {
  concealed: boolean;
  showTranslation: boolean;
}

/** Off, Below and Hold: each sentence with its English (if any) under it. */
function SentenceList({
  passage,
  sentences,
  active,
  addedWords,
  onTokenTap,
  translations,
  isTranslating,
  unknownSurfaceSet,
  marks,
  concealed,
  showTranslation,
}: SentenceListProps) {
  const hold = useHoldToReveal();
  return (
    <div
      className={cn('space-y-3', concealed && 'select-none')}
      style={concealed ? { WebkitTouchCallout: 'none' } : undefined}
      {...(concealed ? hold.handlers : {})}
    >
      {sentences.map((sentence, idx) => (
        <div key={sentence.start} className="space-y-1">
          <SentenceProse
            passage={passage}
            sentence={sentence}
            active={active}
            addedWords={addedWords}
            onTokenTap={onTokenTap}
            unknownSurfaceSet={unknownSurfaceSet}
            marks={marks}
          />
          {showTranslation && (
            <TranslationCell
              text={translations?.[idx]}
              isTranslating={isTranslating}
              concealed={concealed}
              revealed={hold.revealed}
              className="text-[0.875em] italic text-muted-foreground leading-relaxed pl-3 border-l-2 border-border"
            />
          )}
        </div>
      ))}
    </div>
  );
}

interface ParallelViewProps {
  passage: string;
  sentences: TokenizeResult['sentences'];
  active: ReadonlySet<number>;
  addedWords: Set<string>;
  onTokenTap: (tokenStart: number) => void;
  translations: string[] | null;
  isTranslating: boolean;
  unknownSurfaceSet: Set<string> | null;
  /** This Text's word marks by lowercased surface. */
  marks: Map<string, WordMarkState>;
}

function ParallelView({
  passage,
  sentences,
  active,
  addedWords,
  onTokenTap,
  translations,
  isTranslating,
  unknownSurfaceSet,
  marks,
}: ParallelViewProps) {
  const [mobileSide, setMobileSide] = useState<ParallelSide>('source');
  // Finger offset while a horizontal drag is under way; null when not dragging.
  const [dragPx, setDragPx] = useState<number | null>(null);
  const viewportRef = useRef<HTMLDivElement>(null);
  const gestureRef = useRef<Gesture | null>(null);
  // A swipe's release can produce a click; swallow clicks for a moment after one, and only
  // then (a browser often sends no click after a drag, and the next real tap must count).
  const suppressClicksUntilRef = useRef(0);

  const onTouchStart = (e: TouchEvent) => {
    const t = e.touches[0];
    gestureRef.current =
      t && e.touches.length === 1 && !window.matchMedia?.(MD_UP).matches
        ? { x: t.clientX, y: t.clientY, time: e.timeStamp, axis: null }
        : null;
  };

  // The page scrolls vertically as usual (`touch-pan-y`); a gesture that starts out horizontal
  // drags the two sides under the finger instead.
  const onTouchMove = (e: TouchEvent) => {
    const g = gestureRef.current;
    const t = e.touches[0];
    if (!g || !t) return;
    if (e.touches.length > 1) {
      // A second finger: this is a pinch (text size), not a swipe.
      gestureRef.current = null;
      setDragPx(null);
      return;
    }
    const dx = t.clientX - g.x;
    const dy = t.clientY - g.y;
    if (g.axis === null) {
      if (Math.max(Math.abs(dx), Math.abs(dy)) < AXIS_LOCK_PX) return;
      g.axis = Math.abs(dx) > Math.abs(dy) ? 'x' : 'y';
    }
    if (g.axis !== 'x') return;
    // Past either end the drag resists, like a native pager.
    const pastEnd = (mobileSide === 'source' && dx > 0) || (mobileSide === 'translation' && dx < 0);
    setDragPx(pastEnd ? dx * EDGE_RESISTANCE : dx);
  };

  const onTouchEnd = (e: TouchEvent) => {
    const g = gestureRef.current;
    gestureRef.current = null;
    const t = e.changedTouches[0];
    setDragPx(null);
    if (!g || !t || g.axis !== 'x') return;
    suppressClicksUntilRef.current = e.timeStamp + SWIPE_CLICK_GUARD_MS;
    const dx = t.clientX - g.x;
    const width = viewportRef.current?.clientWidth ?? 0;
    const flick = Math.abs(dx) > FLICK_MIN_PX && e.timeStamp - g.time < FLICK_MAX_MS;
    if (Math.abs(dx) < Math.max(SWIPE_MIN_PX, width * SWIPE_MIN_SHARE) && !flick) return;
    setMobileSide(dx < 0 ? 'translation' : 'source');
  };

  const shift = `calc(${mobileSide === 'translation' ? '-50%' : '0%'} + ${dragPx ?? 0}px)`;

  return (
    <div>
      <MobileParallelToggle side={mobileSide} onChange={setMobileSide} />
      {/* Phones: a two-page pager, one side in view. Each sentence and its English share a grid
          row, so both sides keep the same height and the reading position survives a swipe.
          From md up both columns show side by side. */}
      <div
        ref={viewportRef}
        data-side-shown={mobileSide}
        className="overflow-clip touch-pan-y md:overflow-visible md:touch-auto"
        onTouchStart={onTouchStart}
        onTouchMove={onTouchMove}
        onTouchEnd={onTouchEnd}
        onTouchCancel={onTouchEnd}
        onClickCapture={(e) => {
          if (e.timeStamp < suppressClicksUntilRef.current) e.stopPropagation();
        }}
      >
        <div
          className={cn(
            'grid w-[200%] grid-cols-2 gap-y-3 md:w-full md:gap-x-6',
            '[transform:translateX(var(--parallel-shift))] md:[transform:none]',
            dragPx === null && 'transition-transform duration-300 ease-out'
          )}
          style={{ '--parallel-shift': shift } as CSSProperties}
        >
          {sentences.map((sentence, idx) => (
            <Fragment key={sentence.start}>
              <div data-row={idx} data-side="source" className="pr-4 md:pr-0">
                <SentenceProse
                  passage={passage}
                  sentence={sentence}
                  active={active}
                  addedWords={addedWords}
                  onTokenTap={onTokenTap}
                  unknownSurfaceSet={unknownSurfaceSet}
                  marks={marks}
                />
              </div>
              <div data-row={idx} data-side="translation" className="pl-4 md:pl-0">
                {/* Phones show one side at a time, so the English reads at full size and
                    contrast; muted only next to the target text. */}
                <TranslationCell
                  text={translations?.[idx]}
                  isTranslating={isTranslating}
                  className="text-[1.125em] leading-relaxed text-foreground md:text-[1em] md:text-muted-foreground"
                />
              </div>
            </Fragment>
          ))}
        </div>
      </div>
    </div>
  );
}

const MD_UP = '(min-width: 768px)';
// A finger wobbles several px during a plain tap; only past this is it a swipe.
const AXIS_LOCK_PX = 14;
const SWIPE_MIN_PX = 60;
const SWIPE_CLICK_GUARD_MS = 350;
const SWIPE_MIN_SHARE = 0.2;
const FLICK_MIN_PX = 30;
const FLICK_MAX_MS = 250;
const EDGE_RESISTANCE = 0.3;

interface Gesture {
  x: number;
  y: number;
  time: number;
  axis: 'x' | 'y' | null;
}

interface SentenceProseProps {
  passage: string;
  sentence: TokenizeResult['sentences'][number];
  active: ReadonlySet<number>;
  addedWords: Set<string>;
  onTokenTap: (tokenStart: number) => void;
  unknownSurfaceSet: Set<string> | null;
  /** This Text's word marks by lowercased surface. */
  marks: Map<string, WordMarkState>;
}

function SentenceProse({
  passage,
  sentence,
  active,
  addedWords,
  onTokenTap,
  unknownSurfaceSet,
  marks,
}: SentenceProseProps) {
  const nodes: ReactNode[] = [];
  let cursor = sentence.start;
  for (const tok of sentence.tokens) {
    if (tok.start > cursor) {
      nodes.push(<span key={`gap-${cursor}`}>{passage.slice(cursor, tok.start)}</span>);
    }
    const surface = tok.text.toLowerCase();
    const mark = marks.get(surface);
    nodes.push(
      <Token
        key={tok.start}
        text={tok.text}
        tokenStart={tok.start}
        isActive={active.has(tok.start)}
        isAdded={addedWords.has(surface.trim()) || mark === 'added'}
        isLookedUp={mark === 'lookedUp'}
        isUnknown={unknownSurfaceSet?.has(surface) ?? false}
        onTokenTap={onTokenTap}
      />
    );
    cursor = tok.end;
  }
  if (cursor < sentence.end) {
    nodes.push(<span key={`gap-${cursor}`}>{passage.slice(cursor, sentence.end)}</span>);
  }
  return (
    <div className="whitespace-pre-wrap break-words text-[1.125em] leading-relaxed text-foreground">
      {nodes}
    </div>
  );
}

interface TranslationCellProps {
  text: string | undefined;
  isTranslating: boolean;
  /** Hold mode: the text keeps its space but shows only while `revealed` (a hold). */
  concealed?: boolean;
  revealed?: boolean;
  className?: string;
}

const isHoldKey = (e: KeyboardEvent) => e.key === ' ' || e.key === 'Enter';

const MIN_TEXT_SCALE = 0.75;
const MAX_TEXT_SCALE = 2.5;

const touchDistance = (touches: TouchEvent['touches']) => {
  const a = touches[0];
  const b = touches[1];
  return a && b ? Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY) : 0;
};

/**
 * Reading text size, pinched with two fingers on touch screens and remembered
 * (`readerStore.textScale`). Every size inside is in `em`, so the passage and its English
 * scale together. `touch-pan-y` turns off the browser's own pinch zoom here (the page would
 * zoom, not the text), while one-finger scrolling stays native.
 */
function PinchTextSize({ children }: { children: ReactNode }) {
  const textScale = useReaderStore((s) => s.textScale);
  const setTextScale = useReaderStore((s) => s.setTextScale);
  const [liveScale, setLiveScale] = useState<number | null>(null);
  const pinchRef = useRef<{ distance: number; scale: number } | null>(null);
  const scale = liveScale ?? textScale;

  const onTouchStart = (e: TouchEvent) => {
    if (e.touches.length !== 2) return;
    pinchRef.current = { distance: touchDistance(e.touches), scale: textScale };
  };
  const onTouchMove = (e: TouchEvent) => {
    const pinch = pinchRef.current;
    if (!pinch || e.touches.length !== 2 || pinch.distance === 0) return;
    const next = (pinch.scale * touchDistance(e.touches)) / pinch.distance;
    setLiveScale(Math.min(MAX_TEXT_SCALE, Math.max(MIN_TEXT_SCALE, next)));
  };
  const onTouchEnd = (e: TouchEvent) => {
    if (!pinchRef.current || e.touches.length >= 2) return;
    pinchRef.current = null;
    if (liveScale !== null) setTextScale(liveScale);
    setLiveScale(null);
  };

  return (
    <div
      className="touch-pan-y"
      style={{ fontSize: `${scale}rem` }}
      onTouchStart={onTouchStart}
      onTouchMove={onTouchMove}
      onTouchEnd={onTouchEnd}
      onTouchCancel={onTouchEnd}
    >
      {children}
    </div>
  );
}

// Longer than a slow tap (taps run up to ~300ms), shorter than the system long-press.
const HOLD_DELAY_MS = 400;
const HOLD_SLOP_PX = 14;

/**
 * Hold mode: pressing and holding anywhere in the passage reveals every English line until
 * release, so the finger never covers the line being read. A short delay and a movement slop
 * keep taps and scrolls from flashing it; the click that ends a hold is swallowed so it never
 * looks up a word. Space/Enter on a concealed line does the same from the keyboard.
 */
function useHoldToReveal() {
  const [revealed, setRevealed] = useState(false);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const startRef = useRef<{ x: number; y: number } | null>(null);
  const heldRef = useRef(false);

  const clearTimer = () => {
    if (timerRef.current) clearTimeout(timerRef.current);
    timerRef.current = null;
  };
  useEffect(() => clearTimer, []);

  const release = () => {
    clearTimer();
    startRef.current = null;
    setRevealed(false);
  };

  const handlers = {
    onPointerDown: (e: PointerEvent) => {
      clearTimer();
      heldRef.current = false;
      startRef.current = { x: e.clientX, y: e.clientY };
      timerRef.current = setTimeout(() => {
        heldRef.current = true;
        setRevealed(true);
      }, HOLD_DELAY_MS);
    },
    onPointerMove: (e: PointerEvent) => {
      const start = startRef.current;
      if (!start || heldRef.current) return;
      if (Math.hypot(e.clientX - start.x, e.clientY - start.y) > HOLD_SLOP_PX) release();
    },
    onPointerUp: release,
    onPointerCancel: release,
    onPointerLeave: release,
    onClickCapture: (e: MouseEvent) => {
      if (!heldRef.current) return;
      heldRef.current = false;
      e.stopPropagation();
    },
    onContextMenu: (e: MouseEvent) => e.preventDefault(),
    onKeyDown: (e: KeyboardEvent) => {
      if (!isHoldKey(e) || !(e.target as HTMLElement).hasAttribute('data-hold-cell')) return;
      e.preventDefault();
      setRevealed(true);
    },
    onKeyUp: (e: KeyboardEvent) => {
      if (isHoldKey(e)) setRevealed(false);
    },
  };

  return { revealed, handlers };
}

function TranslationCell({
  text,
  isTranslating,
  concealed = false,
  revealed = false,
  className,
}: TranslationCellProps) {
  if (text && concealed) {
    return (
      <div className={className}>
        <span
          role="button"
          tabIndex={0}
          aria-label="Hold to show the English"
          data-hold-cell=""
          data-revealed={revealed}
          className={cn(
            'cursor-pointer rounded box-decoration-clone',
            'focus:outline-none focus-visible:ring-2 focus-visible:ring-ring',
            !revealed && 'bg-muted text-transparent'
          )}
        >
          {text}
        </span>
      </div>
    );
  }
  return (
    <div className={className}>
      {text ? (
        text
      ) : isTranslating ? (
        <span className="inline-flex items-center gap-2 text-muted-foreground/70">
          <Loader2 className="h-3 w-3 animate-spin" />
          <span className="text-xs">Translating…</span>
        </span>
      ) : (
        <span className="italic opacity-50">—</span>
      )}
    </div>
  );
}

interface MobileParallelToggleProps {
  side: ParallelSide;
  onChange: (side: ParallelSide) => void;
}

function MobileParallelToggle({ side, onChange }: MobileParallelToggleProps) {
  return (
    <div
      className="md:hidden inline-flex rounded-md border border-border overflow-hidden text-xs"
      role="group"
      aria-label="Which column to show"
    >
      {(['source', 'translation'] as const).map((v) => (
        <button
          key={v}
          type="button"
          onClick={() => onChange(v)}
          aria-pressed={side === v}
          className={cn(
            'px-3 py-1 transition-colors',
            side === v ? 'bg-primary/15 text-foreground' : 'text-muted-foreground hover:bg-muted'
          )}
        >
          {v === 'source' ? 'Target' : 'English'}
        </button>
      ))}
    </div>
  );
}
