import type { PendingCard, SessionCard, SessionState } from 'shared';

/**
 * Local session changes that the server has not confirmed yet.
 *
 * A server refresh must not discard them: `mergeServerState` replays unconfirmed
 * operations on top of the fetched snapshot. Ordering is purely client-side via a
 * monotonically increasing sequence number (`seq` in the store).
 */
export type SyncList = 'cards' | 'pending';
export type SyncStatus = 'saving' | 'failed' | 'settled';

export interface SyncOp {
  /** Unique per operation; a late response from a superseded op must not touch its successor. */
  opId: number;
  list: SyncList;
  kind: 'add' | 'remove';
  /** The item being added or removed (kept for removes so a failure can show it again). */
  item: SessionCard | PendingCard;
  status: SyncStatus;
  /** Store `seq` when the server confirmed this op; only meaningful when settled. */
  settledSeq: number;
}

/**
 * Merge a server snapshot with local unconfirmed operations.
 * `fetchStartSeq` is the store `seq` when the fetch began: an op settled after that
 * point may not be reflected in the snapshot yet, so it is still replayed.
 */
export function mergeServerState(
  server: SessionState,
  ops: SyncOp[],
  fetchStartSeq: number
): { state: SessionState; ops: SyncOp[] } {
  let cards = [...server.cards];
  let pendingQueue = [...server.pendingQueue];

  const keep: SyncOp[] = [];
  for (const op of ops) {
    if (op.status === 'settled' && op.settledSeq <= fetchStartSeq) continue; // snapshot has it
    keep.push(op);

    const inServer = (op.list === 'cards' ? cards : pendingQueue).some((c) => c.id === op.item.id);
    if (op.kind === 'add' && !inServer) {
      if (op.list === 'cards') cards.push(op.item as SessionCard);
      else pendingQueue.push(op.item as PendingCard);
    } else if (op.kind === 'remove' && op.status !== 'failed') {
      // in-flight or just-confirmed removes stay hidden; a failed remove shows the item again
      if (op.list === 'cards') cards = cards.filter((c) => c.id !== op.item.id);
      else pendingQueue = pendingQueue.filter((c) => c.id !== op.item.id);
    }
  }
  return { state: { cards, pendingQueue }, ops: keep };
}

/** Ids of items the user should see flagged "not saved" (failed add, or failed remove). */
export function failedIds(ops: SyncOp[]): Set<string> {
  return new Set(ops.filter((o) => o.status === 'failed').map((o) => o.item.id));
}
