// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, fireEvent, cleanup, waitFor } from '@testing-library/react';
import type { PdfSection } from 'shared';

const scout = vi.fn();
vi.mock('@/lib/api/pdf', () => ({ pdfApi: { scout: (...a: unknown[]) => scout(...a) } }));
vi.mock('@/hooks/useSettings', () => ({
  useSettingsStore: (sel: (s: unknown) => unknown) => sel({ settings: { defaultDeck: 'D' } }),
}));

import { PdfScoutStep } from './PdfScoutStep';

afterEach(() => {
  cleanup();
  scout.mockReset();
});

describe('PdfScoutStep', () => {
  it('makes no request on open; Start makes exactly one', async () => {
    scout.mockResolvedValue({ sections: [] });
    render(
      <PdfScoutStep
        sectionsToScout={[{ id: 'a' } as PdfSection]}
        sourceTag=""
        onSourceTagChange={() => {}}
        onScouted={() => {}}
      />
    );
    await new Promise((r) => setTimeout(r, 10));
    expect(scout).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText(/Start scout/));
    await waitFor(() => expect(scout).toHaveBeenCalledTimes(1));
  });
});
