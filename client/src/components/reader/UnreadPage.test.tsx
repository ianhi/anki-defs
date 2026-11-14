// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, cleanup, screen, fireEvent, waitFor } from '@testing-library/react';
import type { TextWithPages } from 'shared';

const transcribePage = vi.fn();
const estimate = vi.fn();
const transcribeAll = vi.fn();
vi.mock('@/lib/api/texts', () => ({
  TEXTS_QUERY_KEY: ['reader', 'texts'],
  textQueryKey: (id: string) => ['reader', 'text', id],
  textsApi: {
    transcribePage: (...a: unknown[]) => transcribePage(...a),
    estimateTranscribeAll: (...a: unknown[]) => estimate(...a),
    transcribeAll: (...a: unknown[]) => transcribeAll(...a),
  },
}));
vi.mock('@/lib/pdf', () => ({ renderPageToBlob: () => Promise.resolve(new Blob(['x'])) }));
vi.mock('./pdfDoc', () => ({ pdfDocFor: () => Promise.resolve({}) }));

import { UnreadPage } from './UnreadPage';
import { QueryWrapper } from './testUtils';

const scan: TextWithPages = {
  id: 't1',
  language: 'bn-IN',
  title: 'PDF',
  source: 'pdf',
  pageCount: 3,
  position: 0,
  createdAt: 1,
  updatedAt: 1,
  pdf: { fileName: 'a.pdf', fileHash: 'h', textLayer: false, hasFile: true },
  pages: [0, 1, 2].map((index) => ({ index, content: null })),
};

afterEach(() => {
  cleanup();
  transcribePage.mockReset();
  estimate.mockReset();
  transcribeAll.mockReset();
});

describe('UnreadPage', () => {
  it('makes no request until a button is tapped, and a double tap pays once', async () => {
    transcribePage.mockResolvedValue({ text: 'পাতা' });
    estimate.mockResolvedValue(3);
    transcribeAll.mockImplementation(async function* () {
      yield { type: 'done', data: null };
    });
    render(<UnreadPage text={scan} page={1} />, { wrapper: QueryWrapper });
    await new Promise((r) => setTimeout(r, 20));
    expect(transcribePage).not.toHaveBeenCalled();
    expect(estimate).not.toHaveBeenCalled();
    expect(transcribeAll).not.toHaveBeenCalled();

    const readPage = screen.getByRole('button', { name: /read page 2 \(1 ai call\)/i });
    fireEvent.click(readPage);
    fireEvent.click(readPage);
    await waitFor(() => expect(transcribePage).toHaveBeenCalledTimes(1));
    expect(transcribePage.mock.calls[0]![1]).toBe(1);
    await waitFor(() => expect((readPage as HTMLButtonElement).disabled).toBe(false));

    fireEvent.click(screen.getByRole('button', { name: /read all \(3 ai calls\)/i }));
    await waitFor(() => expect(transcribeAll).toHaveBeenCalledTimes(1));
    expect(transcribeAll.mock.calls[0]![2]).toBe(3); // the confirmed total
    expect(transcribePage).toHaveBeenCalledTimes(1);
  });
});
