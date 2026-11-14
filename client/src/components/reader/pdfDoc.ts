import type { PDFDocumentProxy } from 'pdfjs-dist/types/src/display/api';
import { loadPdf } from '@/lib/pdf';
import { textsApi } from '@/lib/api/texts';
import { usePdfSource } from './sourceStore';

let cached: { textId: string; doc: PDFDocumentProxy } | null = null;

/**
 * The parsed PDF of a Text, for rendering unread pages: the one just opened on the PDF
 * screen, else the file kept on the server (a free download), parsed once and remembered.
 */
export async function pdfDocFor(textId: string): Promise<PDFDocumentProxy> {
  const opened = usePdfSource.getState().pdf;
  if (opened?.textId === textId) return opened.doc;
  if (cached?.textId === textId) return cached.doc;
  const blob = await textsApi.file(textId);
  const { doc } = await loadPdf(new File([blob], 'book.pdf', { type: 'application/pdf' }));
  cached = { textId, doc };
  return doc;
}
