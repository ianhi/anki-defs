// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, cleanup, waitFor, screen, fireEvent } from '@testing-library/react';
import type { ScoutedSection } from 'shared';

const estimateExtract = vi.fn();
const extract = vi.fn();
vi.mock('@/lib/api/pdf', () => ({
  pdfApi: {
    estimateExtract: (...a: unknown[]) => estimateExtract(...a),
    extract: (...a: unknown[]) => extract(...a),
  },
}));
vi.mock('@/hooks/useSettings', () => ({
  useSettingsStore: (sel: (s: unknown) => unknown) => sel({ settings: { defaultDeck: 'D' } }),
}));
vi.mock('@/lib/pdf', () => ({ getSectionText: () => 'text' }));

import { PdfExtractStep } from './PdfExtractStep';

const section = {
  id: 's1',
  heading: 'H',
  contentType: 'vocab',
  relatedTo: [],
  suggestedTags: [],
} as unknown as ScoutedSection;

const renderStep = () =>
  render(
    <PdfExtractStep
      outline={{} as never}
      scouted={[section]}
      selectedIds={new Set(['s1'])}
      sourceTag=""
      onBack={() => {}}
      onRestart={() => {}}
    />
  );

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  estimateExtract.mockReset();
  extract.mockReset();
});

describe('PdfExtractStep', () => {
  it('estimates on open but extracts only after Start, with the confirmed count', async () => {
    estimateExtract.mockResolvedValue({ plannedCalls: 3 });
    extract.mockImplementation(async function* () {});
    renderStep();
    const start = await screen.findByText(/Start extract \(3 AI calls\)/);
    expect(extract).not.toHaveBeenCalled();
    fireEvent.click(start);
    await waitFor(() => expect(extract).toHaveBeenCalledTimes(1));
    expect(extract.mock.calls[0]![0]).toMatchObject({ confirmedCalls: 3 });
  });
});
