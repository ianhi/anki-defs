/**
 * Verifying that a card we believe was added still exists in Anki.
 *
 * Only an unambiguous "note not found" answer from our server counts as `missing`.
 * Every other outcome (HTTP error, network failure, timeout, abort, unparseable
 * body) is `unknown` -- the caller must not take destructive action on it.
 */
export type NoteVerification = 'exists' | 'missing' | 'unknown';

/** Exact message the server's GET /api/anki/notes/<id> returns with a 404 for a missing note. */
export const NOTE_NOT_FOUND_MESSAGE = 'Note not found';

export function classifyNoteResponse(status: number, body: unknown): NoteVerification {
  if (status >= 200 && status < 300) return 'exists';
  const error =
    typeof body === 'object' && body !== null ? (body as { error?: unknown }).error : undefined;
  if (status === 404 && error === NOTE_NOT_FOUND_MESSAGE) return 'missing';
  return 'unknown';
}

export async function verifyNoteAt(url: string, signal?: AbortSignal): Promise<NoteVerification> {
  try {
    const response = await fetch(url, { signal });
    const body: unknown = await response.json().catch(() => null);
    return classifyNoteResponse(response.status, body);
  } catch {
    // fetch rejects only on network failure, timeout or abort: none is evidence of absence.
    return 'unknown';
  }
}
