// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, cleanup, waitFor } from '@testing-library/react';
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

const renderStep = (onBack = () => {}) =>
  render(
    <PdfExtractStep
      outline={{} as never}
      scouted={[section]}
      selectedIds={new Set(['s1'])}
      sourceTag=""
      onBack={onBack}
      onRestart={() => {}}
    />
  );

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  estimateExtract.mockReset();
  extract.mockReset();
});

describe('PdfExtractStep estimate-and-confirm', () => {
  it('sends the confirmed estimate with the extract request after the user agrees', async () => {
    estimateExtract.mockResolvedValue({ plannedCalls: 9 });
    extract.mockImplementation(async function* () {});
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
    renderStep();
    await waitFor(() => expect(extract).toHaveBeenCalledTimes(1));
    expect(confirm).toHaveBeenCalledTimes(1);
    expect(extract.mock.calls[0]![0]).toMatchObject({ confirmedCalls: 9 });
  });

  it('makes no extract request when the user declines', async () => {
    estimateExtract.mockResolvedValue({ plannedCalls: 9 });
    vi.spyOn(window, 'confirm').mockReturnValue(false);
    const onBack = vi.fn();
    renderStep(onBack);
    await waitFor(() => expect(onBack).toHaveBeenCalled());
    expect(extract).not.toHaveBeenCalled();
  });
});
