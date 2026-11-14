// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, fireEvent, cleanup, waitFor } from '@testing-library/react';
import type { PdfSection } from 'shared';

const scout = vi.fn();
vi.mock('@/lib/api/pdf', () => ({ pdfApi: { scout: (...a: unknown[]) => scout(...a) } }));
vi.mock('@/hooks/useCardDestination', () => ({
  useCardDestination: () => ({ deck: 'D', language: 'en', tags: [] }),
}));

import { PdfScoutStep } from './PdfScoutStep';

afterEach(() => {
  cleanup();
  scout.mockReset();
});

describe('PdfScoutStep', () => {
  it('makes no request on open; Start makes exactly one', async () => {
    scout.mockResolvedValue({ sections: [] });
    render(<PdfScoutStep sectionsToScout={[{ id: 'a' } as PdfSection]} onScouted={() => {}} />);
    await new Promise((r) => setTimeout(r, 10));
    expect(scout).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText(/Start scout/));
    await waitFor(() => expect(scout).toHaveBeenCalledTimes(1));
  });
});
