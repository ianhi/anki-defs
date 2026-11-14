import { useState, useMemo } from 'react';
import type { ScoutedSection } from 'shared';
import { useLeaveWarning } from '@/lib/leaveGuard';
import { PdfScoutStep } from './PdfScoutStep';
import { PdfExtractStep } from './PdfExtractStep';
import { usePdfSource } from '../reader/sourceStore';

type Step = 'scout' | 'extract';

/** `/reader/pdf/cards`: scout then extract cards from the chapters picked on the PDF screen. */
export function PdfPage() {
  const pdf = usePdfSource((s) => s.pdf);
  const chapterIds = usePdfSource((s) => s.chapterIds);
  const [step, setStep] = useState<Step>('scout');
  const [scouted, setScouted] = useState<ScoutedSection[]>([]);
  const [sourceTag, setSourceTag] = useState(pdf?.sourceTag ?? '');
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());

  // Filter sections to only those belonging to selected chapters.
  // Memoized to avoid new array references triggering scout re-fire.
  const sectionsForScout = useMemo(() => {
    if (!pdf) return [];
    const ids = new Set(
      pdf.outline.chapters.filter((ch) => chapterIds.includes(ch.id)).flatMap((ch) => ch.sectionIds)
    );
    return pdf.outline.sections.filter((s) => ids.has(s.id));
  }, [pdf, chapterIds]);

  // Scout and extract results are paid for and live only in component state.
  useLeaveWarning(
    'Leaving now discards the scouted sections and any extracted cards that are not yet added to Anki. Leave anyway?'
  );

  if (!pdf) return <p className="p-4 text-sm text-muted-foreground">No PDF chosen.</p>;

  return (
    <div className="flex flex-col h-full">
      <div className="flex-1 overflow-auto max-sm:pt-[var(--header-h,0px)]">
        {step === 'scout' && (
          <PdfScoutStep
            sectionsToScout={sectionsForScout}
            sourceTag={sourceTag}
            onSourceTagChange={setSourceTag}
            onScouted={(list, picked) => {
              setScouted(list);
              setSelectedIds(picked);
              setStep('extract');
            }}
          />
        )}

        {step === 'extract' && (
          <PdfExtractStep
            outline={pdf.outline}
            scouted={scouted}
            selectedIds={selectedIds}
            sourceTag={sourceTag}
            onBack={() => setStep('scout')}
            onRestart={() => {
              setScouted([]);
              setSelectedIds(new Set());
              setStep('scout');
            }}
          />
        )}
      </div>
    </div>
  );
}
