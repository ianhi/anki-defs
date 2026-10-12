import { describe, it, expect, vi, afterEach } from 'vitest';
import { classifyNoteResponse, verifyNoteAt } from './noteVerification';

afterEach(() => vi.unstubAllGlobals());

const respond = (status: number, body: unknown) =>
  vi.fn().mockResolvedValue({ status, json: () => Promise.resolve(body) });

describe('note verification outcome', () => {
  it('maps only an explicit not-found answer to missing', () => {
    expect(classifyNoteResponse(200, { note: {} })).toBe('exists');
    expect(classifyNoteResponse(404, { error: 'Note not found' })).toBe('missing');
  });

  it('treats other HTTP failures, including a bare 404, as unknown', () => {
    expect(classifyNoteResponse(500, { error: 'AnkiConnect unreachable' })).toBe('unknown');
    expect(classifyNoteResponse(404, null)).toBe('unknown');
    expect(classifyNoteResponse(404, { error: 'Not found' })).toBe('unknown');
  });

  it('treats network errors and aborts as unknown', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
    expect(await verifyNoteAt('/api/anki/notes/1')).toBe('unknown');

    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new DOMException('aborted', 'AbortError')));
    expect(await verifyNoteAt('/api/anki/notes/1')).toBe('unknown');
  });

  it('reads the response from the network end to end', async () => {
    vi.stubGlobal('fetch', respond(404, { error: 'Note not found' }));
    expect(await verifyNoteAt('/api/anki/notes/1')).toBe('missing');
  });
});
