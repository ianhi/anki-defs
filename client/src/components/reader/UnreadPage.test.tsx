// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, cleanup, screen, fireEvent, waitFor } from '@testing-library/react';
import type { TextPage } from 'shared';

const putPageImage = vi.fn();
const readPages = vi.fn();
vi.mock('@/lib/api/texts', () => ({
  TEXTS_QUERY_KEY: ['reader', 'texts'],
  textQueryKey: (id: string) => ['reader', 'text', id],
  textsApi: {
    putPageImage: (...a: unknown[]) => putPageImage(...a),
    readPages: (...a: unknown[]) => readPages(...a),
    pageImageUrl: () => 'blob:page',
  },
}));
vi.mock('@/lib/pdf', () => ({ renderPageToBlob: () => Promise.resolve(new Blob(['x'])) }));
vi.mock('./pdfDoc', () => ({ pdfDocFor: () => Promise.resolve({}) }));

import { UnreadPage } from './UnreadPage';
import { QueryWrapper } from './testUtils';
import { makePage, makeText } from './testText';

const pages = ['a', 'b', 'c'].map((id) => makePage({ id, content: null, origin: 'pdf' }));
const scan = makeText({
  kind: 'pdf',
  pdf: { fileName: 'a.pdf', fileHash: 'h', textLayer: false, hasFile: true },
  pages,
});

afterEach(() => {
  cleanup();
  putPageImage.mockReset();
  readPages.mockReset();
});

describe('UnreadPage', () => {
  it('makes no request until a button is tapped, and a double tap pays once', async () => {
    putPageImage.mockImplementation((_t: string, id: string) =>
      Promise.resolve(makePage({ id, content: null, origin: 'pdf', hasImage: true }))
    );
    readPages.mockImplementation(async function* (_t: string, body: { pageIds: string[] }) {
      for (const id of body.pageIds) {
        yield { type: 'page_read', data: makePage({ id, content: 'পাতা', origin: 'pdf' }) };
      }
      yield { type: 'done', data: null };
    });
    render(<UnreadPage text={scan} page={pages[1] as TextPage} />, { wrapper: QueryWrapper });
    await new Promise((r) => setTimeout(r, 20));
    expect(putPageImage).not.toHaveBeenCalled();
    expect(readPages).not.toHaveBeenCalled();

    const readPage = screen.getByRole('button', { name: /read page 2 \(1 ai call\)/i });
    fireEvent.click(readPage);
    fireEvent.click(readPage);
    await waitFor(() => expect(readPages).toHaveBeenCalledTimes(1));
    // The scan page is rendered and uploaded as its photo first (free), then read.
    expect(putPageImage.mock.calls.map((c) => c[1])).toEqual(['b']);
    expect(readPages.mock.calls[0]![1]).toEqual({ pageIds: ['b'], confirmedCalls: 1 });
    await waitFor(() => expect((readPage as HTMLButtonElement).disabled).toBe(false));

    fireEvent.click(screen.getByRole('button', { name: /read all \(3 ai calls\)/i }));
    await waitFor(() => expect(readPages).toHaveBeenCalledTimes(2));
    expect(readPages.mock.calls[1]![1]).toEqual({ pageIds: ['a', 'b', 'c'], confirmedCalls: 3 });
  });
});
