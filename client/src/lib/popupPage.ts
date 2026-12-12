import { create } from 'zustand';
import androidHost from '../../../shared/data/android-host.json' with { type: 'json' };

/**
 * The Android popup: text selected in another app, chosen "Defs" in the selection menu, opens a
 * second WebView at `popupPath` (`shared/data/android-host.json`) with the selection in the URL
 * fragment. It shares this origin's localStorage with the main window, so it never writes it:
 * otherwise its copy of a persisted store (Chat's messages, the Reader's open Text) would
 * overwrite the main window's newer one.
 */

export function isPopupPage(): boolean {
  return typeof window !== 'undefined' && window.location.pathname === androidHost.popupPath;
}

/**
 * localStorage for a persisted store's state. On the popup page writes are dropped; reads pass
 * through when `popupReads` (the theme, the reading text size), else the popup starts empty
 * (Chat's messages belong to the main window).
 */
export function sharedStateStorage(popupReads: boolean) {
  return {
    getItem: (name: string): string | null =>
      isPopupPage() && !popupReads ? null : localStorage.getItem(name),
    setItem: (name: string, value: string): void => {
      if (!isPopupPage()) localStorage.setItem(name, value);
    },
    removeItem: (name: string): void => {
      if (!isPopupPage()) localStorage.removeItem(name);
    },
  };
}

/** What the host passed: one selection per intent. */
export interface PopupSelection {
  /** A fresh id per intent from the host. */
  id: string;
  text: string;
  /** True only on the intent's first load: choosing "Defs" was the tap that pays for one lookup. */
  run: boolean;
}

/** The most characters the host passes; a longer selection arrives as its length only. */
export const POPUP_SELECTION_CHARS = androidHost.popupSelectionChars;

/**
 * Reads `#id=…&text=…&run=1`, or `#id=…&long=<length>` for a selection over
 * [POPUP_SELECTION_CHARS] (a number: its length); null when nothing was selected.
 */
export function parsePopupFragment(hash: string): PopupSelection | number | null {
  const params = new URLSearchParams(hash.replace(/^#/, ''));
  const id = params.get('id') ?? '';
  const long = Number(params.get('long'));
  if (id && long > 0) return long;
  const text = (params.get('text') ?? '').trim();
  if (!text || !id) return null;
  return { id, text, run: params.get('run') === '1' };
}

/** The fragment without `run`, so a reload of the page cannot start the lookup again. */
export function fragmentWithoutRun(selection: PopupSelection): string {
  return `#${new URLSearchParams({ id: selection.id, text: selection.text }).toString()}`;
}

/** Closes the popup window (the host finishes its Activity). */
export function closePopup(): void {
  window.location.assign(androidHost.popupClosePath);
}

/** The language the popup resolved for its selection (from the script); null until then. */
export const usePopupLanguage = create<{ language: string | null }>(() => ({ language: null }));
