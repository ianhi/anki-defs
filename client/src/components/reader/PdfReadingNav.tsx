import { Button } from '../ui/Button';
import { openPage, openSection } from './pdfReading';
import { usePdfSource } from './sourceStore';

/**
 * Previous/Next while reading a PDF's chapter (a section at a time) or its pages. Shown only
 * while the passage is the one opened from the PDF (an edited passage hides it). Moving to a
 * section or a page with free text is free; moving to a page that must be read from its image
 * lands on that page's screen, where its button is: nothing is spent by moving.
 */
export function PdfReadingNav({
  passage,
  expectedScript,
}: {
  passage: string;
  expectedScript: string | undefined;
}) {
  const reading = usePdfSource((s) => s.reading);
  const numPages = usePdfSource((s) => s.pdf?.numPages ?? 0);
  if (!reading || reading.passage !== passage) return null;

  const isPage = reading.kind === 'page';
  const total = isPage ? numPages : reading.sectionIds.length;
  const index = reading.index;
  const first = isPage ? 1 : 0;
  const last = isPage ? total : total - 1;
  const go = (to: number) =>
    isPage ? openPage(to, expectedScript) : openSection(reading.sectionIds, to);

  return (
    <div className="flex items-center justify-between gap-2">
      <Button variant="outline" size="sm" disabled={index <= first} onClick={() => go(index - 1)}>
        Previous {isPage ? 'page' : 'section'}
      </Button>
      <span className="text-xs text-muted-foreground">
        {isPage ? 'Page' : 'Section'} {isPage ? index : index + 1} of {total}
      </span>
      <Button variant="outline" size="sm" disabled={index >= last} onClick={() => go(index + 1)}>
        Next {isPage ? 'page' : 'section'}
      </Button>
    </div>
  );
}
