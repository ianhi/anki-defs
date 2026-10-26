import { useEffect, useState, type RefObject } from 'react';

const PHONE = '(max-width: 639px)';
/** Scrolled less than this from the top, the header always shows. */
const TOP_PX = 8;
/** The header hides only once the content is scrolled past this. */
const HIDE_AFTER_PX = 48;
/** An upward scroll faster than this (a quick swipe) brings the header back. */
const SHOW_SPEED_PX_PER_MS = 0.6;

/**
 * Phones: the header slides away while the content scrolls down and comes back on a quick
 * upward swipe or at the top, like a mobile browser's toolbar. Watches every scroll inside
 * `root` (capture phase: scroll events do not bubble) except inside `aside` panels (lookup
 * sheet, history). Shows again whenever `resetKey` changes (a new screen).
 */
export function useAutoHideHeader(root: RefObject<HTMLElement | null>, resetKey: unknown): boolean {
  const [hidden, setHidden] = useState(false);

  useEffect(() => setHidden(false), [resetKey]);

  useEffect(() => {
    const el = root.current;
    if (!el) return;
    const phone = window.matchMedia?.(PHONE);
    const last = new WeakMap<EventTarget, { top: number; time: number }>();

    const onScroll = (e: Event) => {
      const target = e.target;
      if (!(target instanceof HTMLElement) || target.closest('aside')) return;
      if (!phone?.matches) {
        setHidden(false);
        return;
      }
      const top = target.scrollTop;
      const prev = last.get(target);
      last.set(target, { top, time: e.timeStamp });
      if (top <= TOP_PX) {
        setHidden(false);
        return;
      }
      if (!prev) return;
      const dy = top - prev.top;
      const speed = -dy / Math.max(1, e.timeStamp - prev.time);
      if (dy > 0 && top > HIDE_AFTER_PX) setHidden(true);
      else if (speed > SHOW_SPEED_PX_PER_MS) setHidden(false);
    };

    el.addEventListener('scroll', onScroll, { capture: true, passive: true });
    return () => el.removeEventListener('scroll', onScroll, { capture: true });
  }, [root]);

  return hidden;
}
