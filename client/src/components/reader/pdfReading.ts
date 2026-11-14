import { checkScriptMismatch } from '@/lib/detectScript';
import { getPageText, getSectionText } from '@/lib/pdf';
import { useRouter } from '@/lib/router';
import { useReaderStore } from './readerStore';
import { usePdfSource, type PdfSource } from './sourceStore';

/**
 * What a PDF page offers the Reader:
 * - `saved`: a transcription kept on the server (free to open),
 * - `embedded`: the PDF's own text, which looks right (free),
 * - `suspect`: embedded text in the wrong script for the deck (a broken text layer),
 * - `none`: no text; only the page image can be read (1 AI call, on a tap).
 */
export type PageSource =
  | { kind: 'saved' | 'embedded' | 'suspect'; text: string }
  | { kind: 'none'; text: '' };

/** Embedded text shorter than this is page numbers or stray marks, not a page of text. */
const MIN_EMBEDDED_CHARS = 20;

export function pageSource(
  pdf: PdfSource,
  pageTexts: Record<number, string>,
  page: number,
  expectedScript: string | undefined
): PageSource {
  const saved = pageTexts[page];
  if (saved) return { kind: 'saved', text: saved };
  const embedded = getPageText(pdf.outline, page);
  if (embedded.replace(/\s/g, '').length < MIN_EMBEDDED_CHARS) return { kind: 'none', text: '' };
  return checkScriptMismatch(embedded, expectedScript)
    ? { kind: 'suspect', text: embedded }
    : { kind: 'embedded', text: embedded };
}

function show(text: string) {
  useReaderStore.getState().loadTranscription(text);
  useRouter.getState().navigate('/reader/read');
}

/** Open section `index` of the chapter being read (free: its text is already on the device). */
export function openSection(sectionIds: string[], index: number) {
  const { pdf, setReading } = usePdfSource.getState();
  const id = sectionIds[index];
  if (!pdf || id === undefined) return;
  const text = getSectionText(pdf.outline, id);
  setReading({ kind: 'section', sectionIds, index, passage: text });
  show(text);
}

/**
 * Go to a page. A page with free text opens in the Reader; any other lands on the page screen
 * showing its button. Never makes a request.
 */
export function openPage(page: number, expectedScript: string | undefined) {
  const { pdf, pageTexts, setPage, setReading } = usePdfSource.getState();
  if (!pdf || page < 1 || page > pdf.numPages) return;
  setPage(page);
  const src = pageSource(pdf, pageTexts, page, expectedScript);
  if (src.kind === 'saved' || src.kind === 'embedded') {
    setReading({ kind: 'page', index: page, passage: src.text });
    show(src.text);
  } else {
    setReading(null);
    useRouter.getState().navigate('/reader/pdf');
  }
}
