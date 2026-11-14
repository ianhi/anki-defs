import { useEffect, useState, type RefObject } from 'react';

const PHONE = '(max-width: 639px)';
/** Scrolled less than this from the top, the header always shows. */
const TOP_PX = 4;
/** Scrolling up by more than this (distance, not speed) brings the header back. */
const SHOW_AFTER_PX = 24;

/**
 * Phones: the header overlay (`overlay`, absolutely positioned over the top of `root`) slides
 * away while content scrolls down under it and comes back on an upward scroll of more than
 * SHOW_AFTER_PX, at the top, or on a new screen (`resetKey`).
 *
 * It never resizes the scroll area: the overlay is out of flow, its measured height is published
 * as `--header-h` on `root` for each screen's scroll container to use as top padding, and hiding
 * is only a transform, so nothing under the finger changes size or position.
 *
 * Watches every scroll inside `root` (capture phase: scroll events do not bubble) except inside
 * `aside` panels (lookup sheet, history) and elements marked `data-keep-header`.
 */
export function useAutoHideHeader(
  root: RefObject<HTMLElement | null>,
  overlay: RefObject<HTMLElement | null>,
  resetKey: unknown
): boolean {
  const [hidden, setHidden] = useState(false);

  useEffect(() => setHidden(false), [resetKey]);

  useEffect(() => {
    const rootEl = root.current;
    const overlayEl = overlay.current;
    if (!rootEl || !overlayEl) return;
    const phone = window.matchMedia?.(PHONE);
    let height = 0;

    const measure = () => {
      height = overlayEl.offsetHeight;
      rootEl.style.setProperty('--header-h', phone?.matches ? `${height}px` : '0px');
    };
    measure();
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(measure);
    observer?.observe(overlayEl);
    phone?.addEventListener?.('change', measure);

    // Furthest scroll position reached since the header last showed, per scroller.
    const peak = new WeakMap<EventTarget, number>();

    const onScroll = (e: Event) => {
      const target = e.target;
      if (!(target instanceof HTMLElement) || target.closest('aside, [data-keep-header]')) return;
      if (!phone?.matches) {
        setHidden(false);
        return;
      }
      const top = target.scrollTop;
      const high = Math.max(peak.get(target) ?? 0, top);
      if (top <= TOP_PX) {
        peak.set(target, 0);
        setHidden(false);
      } else if (high - top > SHOW_AFTER_PX) {
        peak.set(target, top);
        setHidden(false);
      } else {
        peak.set(target, high);
        if (top > height) setHidden(true);
      }
    };

    rootEl.addEventListener('scroll', onScroll, { capture: true, passive: true });
    return () => {
      rootEl.removeEventListener('scroll', onScroll, { capture: true });
      observer?.disconnect();
      phone?.removeEventListener?.('change', measure);
      rootEl.style.removeProperty('--header-h');
    };
  }, [root, overlay]);

  return hidden;
}
