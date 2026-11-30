import Markdown from 'react-markdown';
import { useEffect, useRef, type RefObject, type TouchEvent } from 'react';
import { ChevronUp, Loader2, X } from 'lucide-react';
import { cn } from '@/lib/utils';
import { Button } from '../ui/Button';
import { CardPreview } from '../CardPreview';
import type { LookupState } from './useReaderLookup';

interface ReaderPanelProps {
  lookup: LookupState | null;
  history: number[];
  tokenWordFor: (tokenStart: number) => string;
  isExpanded: boolean;
  /** Phones: the sheet is swiped down to a small island at the bottom. */
  minimized: boolean;
  onMinimize: () => void;
  onRestore: () => void;
  leftHanded: boolean;
  onClose: () => void;
  onHistoryTap: (tokenStart: number) => void;
  onRetryWithContext: (assistantMsgId: string, context: string) => void;
  /** The "Name" toggle for the open word; null when the check is not showing. */
  nameState: { isName: boolean; onToggle: () => void } | null;
  /** A card was added from the open word; `surface` is the word as it appears in the text. */
  onCardAdded: (surface: string) => void;
}

export function ReaderPanel({
  lookup,
  history,
  tokenWordFor,
  isExpanded,
  minimized,
  onMinimize,
  onRestore,
  leftHanded,
  onClose,
  onHistoryTap,
  onRetryWithContext,
  nameState,
  onCardAdded,
}: ReaderPanelProps) {
  // Phones: nothing until the first lookup (the hint is a line above the passage); then the
  // Recent strip, and while a word is open its header and definition (~h-[50vh]).
  // Desktop: always the sidebar, with the hint in its header until a word is open.
  // Phones: swiping the sheet's top down shrinks it to an island; swiping the island up or
  // tapping it brings the sheet back. The next word tapped opens the sheet again.
  const swipeStartY = useRef<number | null>(null);
  const asideRef = useRef<HTMLElement>(null);
  const islandRef = useRef<HTMLButtonElement>(null);
  usePanelHeight(asideRef, islandRef, minimized);
  const onSwipeStart = (e: TouchEvent) => {
    swipeStartY.current = e.touches[0]?.clientY ?? null;
  };
  const swipedBy = (e: TouchEvent) => {
    const start = swipeStartY.current;
    swipeStartY.current = null;
    const end = e.changedTouches[0]?.clientY;
    return start === null || end === undefined ? 0 : end - start;
  };

  return (
    <>
      {minimized && (
        <button
          ref={islandRef}
          type="button"
          onClick={onRestore}
          onTouchStart={onSwipeStart}
          onTouchEnd={(e) => {
            if (swipedBy(e) < -SHEET_SWIPE_PX / 2) onRestore();
          }}
          className="md:hidden fixed bottom-3 left-1/2 -translate-x-1/2 z-30 flex items-center gap-2 max-w-[80vw] rounded-full border border-border bg-card px-4 py-2 text-sm shadow-lg touch-none"
          aria-label="Show the definition"
        >
          <ChevronUp className="h-4 w-4 text-muted-foreground flex-shrink-0" />
          <span className="truncate font-medium">{lookup?.word ?? 'Recent words'}</span>
        </button>
      )}
      <aside
        ref={asideRef}
        className={cn(
          'fixed inset-x-0 bottom-0 bg-card border-t border-border z-30 flex flex-col',
          ((!lookup && history.length === 0) || minimized) && 'hidden md:flex',
          'md:left-auto md:right-0 md:top-12 sm:md:top-14 md:bottom-0 md:w-[360px] md:border-l md:border-t-0',
          // Mobile height switches on expand state. Desktop is always full height.
          isExpanded ? 'h-[50vh] md:h-auto' : 'h-auto md:h-auto'
        )}
        aria-label="Definition panel"
      >
        <div
          className="md:hidden flex justify-center pt-2 pb-1 flex-shrink-0 touch-none"
          onTouchStart={onSwipeStart}
          onTouchEnd={(e) => {
            if (swipedBy(e) > SHEET_SWIPE_PX) onMinimize();
          }}
          aria-hidden="true"
        >
          <div className="h-1 w-10 rounded-full bg-muted-foreground/30" />
        </div>
        <div
          onTouchStart={onSwipeStart}
          onTouchEnd={(e) => {
            if (swipedBy(e) > SHEET_SWIPE_PX) onMinimize();
          }}
          className={cn(
            // touch-none: a downward swipe here minimizes the sheet instead of the browser's
            // pull-to-refresh (the page is at the top while the sheet is open).
            'flex items-center justify-between px-3 py-2 border-b border-border flex-shrink-0 touch-none',
            leftHanded ? 'flex-row-reverse' : 'flex-row',
            !lookup && 'hidden md:flex'
          )}
        >
          <div className="flex items-center gap-2 min-w-0">
            <span
              className={cn('text-sm truncate', lookup ? 'font-medium' : 'text-muted-foreground')}
            >
              {lookup?.word ?? 'Tap a word to look it up'}
            </span>
            {lookup?.isStreaming && (
              <Loader2 className="h-3 w-3 animate-spin text-muted-foreground flex-shrink-0" />
            )}
          </div>
          {lookup && (
            <div className="flex items-center gap-1 flex-shrink-0">
              {nameState && (
                <Button
                  variant={nameState.isName ? 'secondary' : 'ghost'}
                  size="sm"
                  className="h-7 px-2 text-xs"
                  aria-pressed={nameState.isName}
                  onClick={nameState.onToggle}
                >
                  Name
                </Button>
              )}
              <Button
                variant="ghost"
                size="icon"
                className="h-7 w-7"
                onClick={onClose}
                title="Close"
              >
                <X className="h-4 w-4" />
              </Button>
            </div>
          )}
        </div>

        {history.length > 0 && (
          <div className="flex-shrink-0 px-2 py-1.5 border-b border-border overflow-x-auto">
            <div className="flex items-center gap-1.5 whitespace-nowrap">
              <span className="text-xs text-muted-foreground flex-shrink-0 pr-1">Recent:</span>
              {history.map((ts) => {
                const isCurrent = lookup?.tokenStart === ts;
                return (
                  <button
                    key={ts}
                    type="button"
                    onClick={() => onHistoryTap(ts)}
                    className={cn(
                      'text-xs px-2 py-0.5 rounded-full border transition-colors flex-shrink-0',
                      isCurrent
                        ? 'bg-yellow-200 dark:bg-yellow-500/30 border-yellow-400 dark:border-yellow-500/50'
                        : 'bg-muted hover:bg-muted/70 border-border'
                    )}
                  >
                    {tokenWordFor(ts)}
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {isExpanded && (
          <div className="flex-1 overflow-y-auto px-3 py-3 space-y-3">
            {!lookup ? (
              <p className="text-sm text-muted-foreground italic">
                Tap a word in the passage to see its definition here.
              </p>
            ) : (
              <>
                {lookup.text && (
                  <div className="prose prose-sm dark:prose-invert max-w-none text-sm leading-relaxed">
                    <Markdown>{lookup.text}</Markdown>
                  </div>
                )}
                {lookup.cardPreviews.map((preview, idx) => (
                  <CardPreview
                    key={`${lookup.tokenStart}-${preview.word}-${idx}`}
                    preview={preview}
                    assistantMsgId={`reader-${lookup.tokenStart}`}
                    onRetryWithContext={onRetryWithContext}
                    onAdded={() => onCardAdded(tokenWordFor(lookup.tokenStart))}
                  />
                ))}
                {lookup.error && (
                  <div className="p-3 rounded bg-destructive/10 border border-destructive/20">
                    <p className="text-sm text-destructive">{lookup.error}</p>
                  </div>
                )}
                {lookup.isStreaming && !lookup.text && lookup.cardPreviews.length === 0 && (
                  <div className="flex items-center gap-2 text-sm text-muted-foreground">
                    <Loader2 className="h-4 w-4 animate-spin" />
                    <span>Looking up…</span>
                  </div>
                )}
              </>
            )}
          </div>
        )}
      </aside>
    </>
  );
}

const SHEET_SWIPE_PX = 40;

const PHONE = '(max-width: 767px)';
/** The island floats `bottom-3` (12px) above the screen's edge. */
const ISLAND_GAP_PX = 12;

/**
 * Phones: how much of the screen's bottom the panel covers (the sheet, or the island and its
 * gap; 0 when neither shows), as `--reader-panel-h` on the Reader, so the passage pads by
 * exactly that and its end is never hidden. Desktop: 0 (the panel is a sidebar there).
 */
function usePanelHeight(
  asideRef: RefObject<HTMLElement | null>,
  islandRef: RefObject<HTMLButtonElement | null>,
  minimized: boolean
) {
  useEffect(() => {
    const aside = asideRef.current;
    const root = aside?.parentElement;
    if (!aside || !root) return;
    const phone = window.matchMedia?.(PHONE);
    const measure = () => {
      const island = islandRef.current;
      const covered = Math.max(
        aside.offsetHeight,
        island ? island.offsetHeight + ISLAND_GAP_PX : 0
      );
      root.style.setProperty('--reader-panel-h', phone?.matches ? `${covered}px` : '0px');
    };
    measure();
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(measure);
    observer?.observe(aside);
    if (islandRef.current) observer?.observe(islandRef.current);
    phone?.addEventListener?.('change', measure);
    return () => {
      observer?.disconnect();
      phone?.removeEventListener?.('change', measure);
      root.style.removeProperty('--reader-panel-h');
    };
    // The island exists only while minimized; the observer follows every size change.
  }, [asideRef, islandRef, minimized]);
}
