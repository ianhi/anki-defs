import { Fragment, memo, useLayoutEffect, useMemo, useRef, useState } from 'react';
import type { KeyboardEvent, ReactNode, TouchEvent } from 'react';
import { Loader2 } from 'lucide-react';
import { cn } from '@/lib/utils';
import { useSessionCards } from '@/hooks/useSessionCards';
import type { TokenizeResult } from '@/lib/tokenize';
import type { TranslationMode } from './readerStore';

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
  isUnknown: boolean;
  onTokenTap: (tokenStart: number) => void;
}

// Exclusive marker priority. A freshly-added word counts as known
// immediately, even if the comprehensibility check hasn't re-run, so it
// wins over the unknown marker.
function tokenMarkerClass(isActive: boolean, isAdded: boolean, isUnknown: boolean): string {
  if (isActive) return '';
  if (isAdded) return 'underline decoration-dotted decoration-green-600/70 underline-offset-4';
  if (isUnknown) return 'underline decoration-wavy decoration-red-500/60 underline-offset-4';
  return '';
}

const Token = memo(function Token({
  text,
  tokenStart,
  isActive,
  isAdded,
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
        'reader-token rounded px-0.5 transition-colors cursor-pointer',
        'hover:bg-yellow-100 dark:hover:bg-yellow-500/20',
        'focus:outline-none focus-visible:ring-2 focus-visible:ring-ring',
        isActive && 'bg-yellow-200 dark:bg-yellow-500/30',
        tokenMarkerClass(isActive, isAdded, isUnknown)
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
}: SentenceViewProps) {
  const sessionCards = useSessionCards();
  const addedWords = useMemo(
    () => sessionCards.getWordsByLemma(),
    [sessionCards.cards, sessionCards.pendingQueue] // eslint-disable-line react-hooks/exhaustive-deps
  );

  if (tokenized.sentences.length === 0) return null;
  if (translationMode === 'parallel') {
    return (
      <ParallelView
        passage={passage}
        sentences={tokenized.sentences}
        activeTokenStart={activeTokenStart}
        addedWords={addedWords}
        onTokenTap={onTokenTap}
        translations={translations}
        isTranslating={isTranslating}
        unknownSurfaceSet={unknownSurfaceSet}
      />
    );
  }

  return (
    <div className="space-y-3">
      {tokenized.sentences.map((sentence, idx) => (
        <div key={sentence.start} className="space-y-1">
          <SentenceProse
            passage={passage}
            sentence={sentence}
            activeTokenStart={activeTokenStart}
            addedWords={addedWords}
            onTokenTap={onTokenTap}
            unknownSurfaceSet={unknownSurfaceSet}
          />
          {(translationMode === 'inline' || translationMode === 'hidden') && (
            <TranslationCell
              text={translations?.[idx]}
              isTranslating={isTranslating}
              concealed={translationMode === 'hidden'}
              className="text-sm italic text-muted-foreground leading-relaxed pl-3 border-l-2 border-border"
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
  activeTokenStart: number | null;
  addedWords: Set<string>;
  onTokenTap: (tokenStart: number) => void;
  translations: string[] | null;
  isTranslating: boolean;
  unknownSurfaceSet: Set<string> | null;
}

function ParallelView({
  passage,
  sentences,
  activeTokenStart,
  addedWords,
  onTokenTap,
  translations,
  isTranslating,
  unknownSurfaceSet,
}: ParallelViewProps) {
  const [mobileSide, setMobileSide] = useState<ParallelSide>('source');
  const showSource = mobileSide === 'source';
  const showTranslation = mobileSide === 'translation';
  const rootRef = useRef<HTMLDivElement>(null);
  const anchorRef = useRef<ReadingAnchor | null>(null);
  const touchStartRef = useRef<{ x: number; y: number } | null>(null);

  // The two sides have different heights, so a switch keeps the sentence row that was at the
  // top of the viewport at the same height on screen.
  const switchSide = (side: ParallelSide) => {
    if (side === mobileSide) return;
    anchorRef.current = rootRef.current ? readingAnchor(rootRef.current, mobileSide) : null;
    setMobileSide(side);
  };

  useLayoutEffect(() => {
    const anchor = anchorRef.current;
    anchorRef.current = null;
    const root = rootRef.current;
    if (!anchor || !root) return;
    const cell = root.querySelector(`[data-side="${mobileSide}"][data-row="${anchor.row}"]`);
    if (!cell) return;
    scrollContainer(root).scrollTop += cell.getBoundingClientRect().top - anchor.top;
  }, [mobileSide]);

  const onTouchStart = (e: TouchEvent) => {
    const t = e.touches[0];
    touchStartRef.current = t ? { x: t.clientX, y: t.clientY } : null;
  };

  // Phones only (both columns show from md up). Never preventDefault: vertical scroll stays native.
  const onTouchEnd = (e: TouchEvent) => {
    const start = touchStartRef.current;
    touchStartRef.current = null;
    const t = e.changedTouches[0];
    if (!start || !t || window.matchMedia?.(MD_UP).matches) return;
    const dx = t.clientX - start.x;
    const dy = t.clientY - start.y;
    if (Math.abs(dx) <= SWIPE_MIN_PX || Math.abs(dx) <= 2 * Math.abs(dy)) return;
    switchSide(dx < 0 ? 'translation' : 'source');
  };

  return (
    <div ref={rootRef} onTouchStart={onTouchStart} onTouchEnd={onTouchEnd}>
      <MobileParallelToggle side={mobileSide} onChange={switchSide} />
      <div className="md:grid md:grid-cols-2 md:gap-x-6 md:gap-y-3">
        {sentences.map((sentence, idx) => (
          <Fragment key={sentence.start}>
            <div data-row={idx} data-side="source" className={cn(!showSource && 'hidden md:block')}>
              <SentenceProse
                passage={passage}
                sentence={sentence}
                activeTokenStart={activeTokenStart}
                addedWords={addedWords}
                onTokenTap={onTokenTap}
                unknownSurfaceSet={unknownSurfaceSet}
              />
            </div>
            <div
              data-row={idx}
              data-side="translation"
              className={cn(!showTranslation && 'hidden md:block')}
            >
              <TranslationCell
                text={translations?.[idx]}
                isTranslating={isTranslating}
                className="text-base leading-relaxed text-muted-foreground"
              />
            </div>
          </Fragment>
        ))}
      </div>
    </div>
  );
}

const MD_UP = '(min-width: 768px)';
const SWIPE_MIN_PX = 60;

interface ReadingAnchor {
  row: number;
  top: number;
}

/** The nearest scrollable ancestor (the page itself when none is). */
function scrollContainer(el: HTMLElement): Element {
  for (let node = el.parentElement; node; node = node.parentElement) {
    const { overflowY } = window.getComputedStyle(node);
    if (overflowY === 'auto' || overflowY === 'scroll') return node;
  }
  return document.scrollingElement ?? document.documentElement;
}

/** The first row on `side` that is still on screen, and where its top sits. */
function readingAnchor(root: HTMLElement, side: ParallelSide): ReadingAnchor | null {
  const container = scrollContainer(root);
  const viewTop =
    container === document.scrollingElement ? 0 : container.getBoundingClientRect().top;
  for (const cell of root.querySelectorAll<HTMLElement>(`[data-side="${side}"]`)) {
    const rect = cell.getBoundingClientRect();
    if (rect.bottom > viewTop) return { row: Number(cell.dataset.row), top: rect.top };
  }
  return null;
}

interface SentenceProseProps {
  passage: string;
  sentence: TokenizeResult['sentences'][number];
  activeTokenStart: number | null;
  addedWords: Set<string>;
  onTokenTap: (tokenStart: number) => void;
  unknownSurfaceSet: Set<string> | null;
}

function SentenceProse({
  passage,
  sentence,
  activeTokenStart,
  addedWords,
  onTokenTap,
  unknownSurfaceSet,
}: SentenceProseProps) {
  const nodes: ReactNode[] = [];
  let cursor = sentence.start;
  for (const tok of sentence.tokens) {
    if (tok.start > cursor) {
      nodes.push(<span key={`gap-${cursor}`}>{passage.slice(cursor, tok.start)}</span>);
    }
    nodes.push(
      <Token
        key={tok.start}
        text={tok.text}
        tokenStart={tok.start}
        isActive={activeTokenStart === tok.start}
        isAdded={addedWords.has(tok.text.toLowerCase().trim())}
        isUnknown={unknownSurfaceSet?.has(tok.text.toLowerCase()) ?? false}
        onTokenTap={onTokenTap}
      />
    );
    cursor = tok.end;
  }
  if (cursor < sentence.end) {
    nodes.push(<span key={`gap-${cursor}`}>{passage.slice(cursor, sentence.end)}</span>);
  }
  return (
    <div className="whitespace-pre-wrap break-words text-lg leading-relaxed text-foreground">
      {nodes}
    </div>
  );
}

interface TranslationCellProps {
  text: string | undefined;
  isTranslating: boolean;
  /** Hold mode: the text keeps its space but shows only while pressed and held. */
  concealed?: boolean;
  className?: string;
}

const isHoldKey = (e: KeyboardEvent) => e.key === ' ' || e.key === 'Enter';

function TranslationCell({
  text,
  isTranslating,
  concealed = false,
  className,
}: TranslationCellProps) {
  const [revealed, setRevealed] = useState(false);
  if (text && concealed) {
    const show = () => setRevealed(true);
    const hide = () => setRevealed(false);
    return (
      <div className={className}>
        <span
          role="button"
          tabIndex={0}
          aria-label="Hold to show the English"
          data-revealed={revealed}
          onPointerDown={show}
          onPointerUp={hide}
          onPointerLeave={hide}
          onPointerCancel={hide}
          onBlur={hide}
          onKeyDown={(e) => {
            if (!isHoldKey(e)) return;
            e.preventDefault();
            show();
          }}
          onKeyUp={(e) => isHoldKey(e) && hide()}
          onContextMenu={(e) => e.preventDefault()}
          style={{ WebkitTouchCallout: 'none' }}
          className={cn(
            'select-none cursor-pointer rounded box-decoration-clone transition-colors',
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
