import type { ExtractedOutline } from '@/lib/pdf';
import { getPageText } from '@/lib/pdf';
import { checkScriptMismatch } from '@/lib/detectScript';

/** Embedded text shorter than this is page numbers or stray marks, not a page of text. */
const MIN_EMBEDDED_CHARS = 20;

/**
 * Each page's embedded text for a new PDF Text, or null where the page has to be read from
 * its image: too little text, or text in the wrong script for the language (a broken text
 * layer). Free: it only reads what pdfjs already extracted.
 */
export function embeddedPages(
  outline: ExtractedOutline,
  numPages: number,
  expectedScript: string | undefined
): Array<string | null> {
  return Array.from({ length: numPages }, (_, i) => {
    const text = getPageText(outline, i + 1);
    if (text.replace(/\s/g, '').length < MIN_EMBEDDED_CHARS) return null;
    return checkScriptMismatch(text, expectedScript) ? null : text;
  });
}
