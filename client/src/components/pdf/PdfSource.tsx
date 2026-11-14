import { useRouter } from '@/lib/router';
import { Button } from '../ui/Button';
import { useDeckScript } from '../reader/useDeckScript';
import { openSection } from '../reader/pdfReading';
import { usePdfSource } from '../reader/sourceStore';
import { PdfUploadStep } from './PdfUploadStep';
import { PdfChapterStep } from './PdfChapterStep';
import { PdfPageStep } from './PdfPageStep';

const NO_TEXT_REASON = 'This PDF has no text; cards from scanned PDFs come later.';

/** `/reader/pdf`: pick a PDF, then read its chapters (text) or its pages (a scan). */
export function PdfSource() {
  const pdf = usePdfSource((s) => s.pdf);
  const mode = usePdfSource((s) => s.mode);
  const { deck, script } = useDeckScript();
  const navigate = useRouter((s) => s.navigate);

  if (!pdf) return <PdfUploadStep />;

  return (
    <div className="space-y-3">
      <div className="max-w-3xl mx-auto flex items-center justify-between gap-2">
        <span className="min-w-0 truncate text-sm font-medium">{pdf.name}</span>
        <Button variant="ghost" size="sm" onClick={() => usePdfSource.getState().clear()}>
          Change PDF
        </Button>
      </div>
      {mode === 'chapters' ? (
        <PdfChapterStep
          outline={pdf.outline}
          onRead={(chapterId) => {
            const chapter = pdf.outline.chapters.find((c) => c.id === chapterId);
            if (chapter) openSection(chapter.sectionIds, 0);
          }}
          onCards={(ids) => {
            usePdfSource.getState().setChapterIds(ids);
            navigate('/reader/pdf/cards');
          }}
          onPages={() => usePdfSource.getState().setMode('pages')}
        />
      ) : (
        <PdfPageStep
          deck={deck}
          expectedScript={script}
          cardsReason={pdf.textLayer ? 'No chapters were found in this PDF.' : NO_TEXT_REASON}
        />
      )}
    </div>
  );
}
