// @vitest-environment jsdom
import { StrictMode } from 'react';
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, fireEvent, cleanup, waitFor } from '@testing-library/react';
import type { PdfSection } from 'shared';

const scout = vi.fn();
vi.mock('@/lib/api/pdf', () => ({ pdfApi: { scout: (...a: unknown[]) => scout(...a) } }));
vi.mock('@/hooks/useSettings', () => ({
  useSettingsStore: (sel: (s: unknown) => unknown) => sel({ settings: { defaultDeck: 'D' } }),
}));

import { PdfScoutStep } from './PdfScoutStep';

const mk = (id: string) => ({ id }) as PdfSection;
const props = { sourceTag: '', onSourceTagChange: () => {}, onScouted: () => {} };

afterEach(() => {
  cleanup();
  scout.mockReset();
});

describe('PdfScoutStep', () => {
  it('fires scout once under StrictMode and rerender, and only retries on click after error', async () => {
    scout.mockRejectedValueOnce(new Error('boom'));
    const ui = (sections: PdfSection[]) => (
      <StrictMode>
        <PdfScoutStep sectionsToScout={sections} {...props} />
      </StrictMode>
    );
    const { rerender } = render(ui([mk('a')]));
    await screen.findByText('boom');
    rerender(ui([mk('a')])); // new array identity, same ids
    await new Promise((r) => setTimeout(r, 10));
    expect(scout).toHaveBeenCalledTimes(1);

    scout.mockResolvedValueOnce({ sections: [] });
    fireEvent.click(screen.getByText('Retry'));
    await waitFor(() => expect(scout).toHaveBeenCalledTimes(2));
  });
});
