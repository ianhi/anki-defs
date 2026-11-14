// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, fireEvent, cleanup, waitFor } from '@testing-library/react';
import type { PdfSource } from '../reader/sourceStore';

const transcribe = vi.fn();
vi.mock('@/lib/api/reader', () => ({
  readerApi: { transcribe: (...a: unknown[]) => transcribe(...a) },
}));
const render_ = vi.fn();
vi.mock('@/lib/pdf', () => ({
  renderPageToBlob: (...a: unknown[]) => render_(...a),
  getPageText: () => '',
  getSectionText: () => '',
}));

import { PdfPageStep } from './PdfPageStep';
import { usePdfSource } from '../reader/sourceStore';

afterEach(() => {
  cleanup();
  transcribe.mockReset();
  render_.mockReset();
  usePdfSource.getState().clear();
});

describe('PdfPageStep', () => {
  it('makes no request on an untranscribed page; the tap makes exactly one', async () => {
    render_.mockResolvedValue(new Blob(['x']));
    transcribe.mockResolvedValue({ text: 'পাতা' });
    usePdfSource
      .getState()
      .setPdf(
        { name: 'a.pdf', hash: 'h', numPages: 3, textLayer: false } as unknown as PdfSource,
        'pages'
      );
    render(<PdfPageStep deck="D" expectedScript="bengali" cardsReason="no text" />);

    fireEvent.click(screen.getByText('Next'));
    await new Promise((r) => setTimeout(r, 10));
    expect(transcribe).not.toHaveBeenCalled();

    const button = screen.getByText(/Read page 2 \(1 AI call\)/);
    fireEvent.click(button);
    fireEvent.click(button);
    await waitFor(() => expect(transcribe).toHaveBeenCalledTimes(1));
    expect(transcribe).toHaveBeenCalledWith(expect.any(Blob), 'D', { hash: 'h', page: 2 });
  });
});
