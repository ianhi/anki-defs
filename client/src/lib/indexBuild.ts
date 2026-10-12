import { CONFIRM_ABOVE_CALLS } from 'shared';

/**
 * AI-call count of a deck index build that the server skipped awaiting the
 * user's confirmation, or null when there is nothing to confirm. The server
 * only reports `indexBuildCalls` for skipped builds above the threshold; the
 * check is repeated here so a stale or odd value never shows a prompt.
 */
export function pendingIndexBuildCalls(indexBuildCalls: number | undefined): number | null {
  return indexBuildCalls !== undefined && indexBuildCalls > CONFIRM_ABOVE_CALLS
    ? indexBuildCalls
    : null;
}
