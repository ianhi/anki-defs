import { create } from 'zustand';
import { confirmLeave } from './leaveGuard';
import { ROUTE_STORAGE_KEY } from './storage-keys';
import { sharedStateStorage } from './popupPage';

const routeStorage = sharedStateStorage(true);

/**
 * The app's screens as URL paths, kept in the browser history so the browser's and the
 * phone's Back/Forward work like the in-app Back.
 *
 * The history always holds exactly the chain of parents of the current screen
 * (`/` → `/reader` → `/reader/read`), so Back goes up exactly one level and never sideways
 * (client/DOCS/interaction-guidelines.md). Going deeper pushes entries; going anywhere else
 * first steps back to the common ancestor, then pushes the rest. An overlay (Settings, Help,
 * History) is one more entry on top, so Back closes it.
 *
 * Screens: `/` (Chat), `/reader`, `/reader/{paste,photo,pdf,story,read}`,
 * `/reader/photo/{words,exercises}`, `/reader/pdf/cards`, and the open Text's own add/edit
 * screens `/reader/read/{paste,photo}` (Back returns to the reading).
 */

export type Overlay = 'settings' | 'help' | 'history';

interface Entry {
  path: string;
  overlay: Overlay | null;
}

const KNOWN_PATHS = new Set([
  '/',
  '/reader',
  '/reader/paste',
  '/reader/photo',
  '/reader/story',
  '/reader/read',
  '/reader/pdf',
  '/reader/photo/words',
  '/reader/photo/exercises',
  '/reader/pdf/cards',
  '/reader/read/paste',
  '/reader/read/photo',
]);

/** Screens whose work (a picked photo's card jobs, scouted PDF sections, pages being added to
 *  the open Text) lives only in memory: a reload or a fresh start opens their parent instead. */
const IN_MEMORY_PATHS = new Set([
  '/reader/photo/words',
  '/reader/photo/exercises',
  '/reader/pdf/cards',
  '/reader/read/paste',
  '/reader/read/photo',
]);

/** Unknown paths land on Chat; in-memory screens reduce to their source screen. */
export function normalizePath(path: string): string {
  const clean = path.replace(/\/+$/, '') || '/';
  if (!KNOWN_PATHS.has(clean)) return '/';
  return IN_MEMORY_PATHS.has(clean) ? (parentOf(clean) ?? '/') : clean;
}

export function parentOf(path: string): string | null {
  if (path === '/') return null;
  const parts = path.split('/').filter(Boolean);
  return parts.length <= 1 ? '/' : `/${parts.slice(0, -1).join('/')}`;
}

/** `/`, then each ancestor, then `path` itself. */
export function chainOf(path: string): string[] {
  const chain: string[] = [];
  for (let p: string | null = path; p !== null; p = parentOf(p)) chain.unshift(p);
  return chain;
}

const depthOf = (e: Entry) => chainOf(e.path).length - 1 + (e.overlay ? 1 : 0);

function remember(path: string) {
  try {
    routeStorage.setItem(ROUTE_STORAGE_KEY, normalizePath(path));
  } catch {
    // storage unavailable (private mode): the place just isn't remembered
  }
}

function remembered(): string {
  try {
    return normalizePath(localStorage.getItem(ROUTE_STORAGE_KEY) ?? '/');
  } catch {
    return '/';
  }
}

interface RouterState extends Entry {
  /** Go to a screen: asks first when the current screen holds unsaved paid work. */
  navigate: (path: string) => void;
  /** Up one level (the in-app Back). */
  up: () => void;
  openOverlay: (overlay: Overlay) => void;
  closeOverlay: () => void;
}

// Entries still to push once a history.go(-n) has landed (popstate is asynchronous).
let pendingPushes: Entry[] | null = null;
// A history.go() we started to undo a refused Back: its popstate is not a user action.
let ignoreNextPop = false;

const current = (): Entry => {
  const { path, overlay } = useRouter.getState();
  return { path, overlay };
};

function push(entries: Entry[]) {
  for (const e of entries) window.history.pushState(e, '', e.path);
  const last = entries[entries.length - 1];
  if (last) useRouter.setState(last);
}

function goTo(target: Entry) {
  const from = current();
  const fromChain = chainOf(from.path);
  const toChain = chainOf(target.path);
  let common = 0;
  while (common < fromChain.length && fromChain[common] === toChain[common]) common++;
  const toPush: Entry[] = toChain.slice(common).map((path) => ({ path, overlay: null }));
  if (target.overlay) toPush.push(target);
  const pops = depthOf(from) - (common - 1);
  if (pops > 0) {
    pendingPushes = toPush;
    window.history.go(-pops);
  } else {
    push(toPush);
  }
}

export const useRouter = create<RouterState>()(() => ({
  path: '/',
  overlay: null,
  navigate: (path) => {
    const target = normalizePathKeepingSource(path);
    const from = current();
    if (target === from.path && !from.overlay) return;
    if (target !== from.path && !confirmLeave()) return;
    remember(target);
    goTo({ path: target, overlay: null });
  },
  up: () => {
    const parent = parentOf(current().path);
    if (parent !== null) useRouter.getState().navigate(parent);
  },
  openOverlay: (overlay) => {
    const from = current();
    if (from.overlay === overlay) return;
    if (from.overlay) {
      window.history.replaceState({ ...from, overlay }, '', from.path);
      useRouter.setState({ overlay });
    } else {
      push([{ path: from.path, overlay }]);
    }
  },
  closeOverlay: () => {
    if (current().overlay) window.history.back();
  },
}));

/** Like normalizePath, but an in-memory screen stays itself while navigating in-app. */
function normalizePathKeepingSource(path: string): string {
  const clean = path.replace(/\/+$/, '') || '/';
  return KNOWN_PATHS.has(clean) ? clean : '/';
}

function onPopState(e: { state: unknown }) {
  const entry: Entry = (e.state as Entry | null) ?? {
    path: normalizePath(window.location.pathname),
    overlay: null,
  };
  if (ignoreNextPop) {
    ignoreNextPop = false;
    return;
  }
  if (pendingPushes) {
    const toPush = pendingPushes;
    pendingPushes = null;
    useRouter.setState(entry);
    push(toPush);
    return;
  }
  // The browser's or phone's Back/Forward.
  const from = current();
  if (entry.path !== from.path && !confirmLeave()) {
    ignoreNextPop = true;
    window.history.go(depthOf(from) - depthOf(entry));
    return;
  }
  remember(entry.path);
  useRouter.setState(entry);
}

/**
 * Start routing: rebuild the parent chain in the history for the URL the app opened at (or,
 * at `/`, the remembered place), so Back works from the first screen. Call once at startup.
 */
export function initRouter(): () => void {
  const opened = normalizePath(window.location.pathname);
  const start = opened === '/' ? remembered() : opened;
  window.history.replaceState({ path: '/', overlay: null } satisfies Entry, '', '/');
  useRouter.setState({ path: '/', overlay: null });
  push(
    chainOf(start)
      .slice(1)
      .map((path) => ({ path, overlay: null }))
  );
  window.addEventListener('popstate', onPopState);
  return () => window.removeEventListener('popstate', onPopState);
}
