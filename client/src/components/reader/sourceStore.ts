import { create } from 'zustand';
import type { PDFDocumentProxy } from 'pdfjs-dist/types/src/display/api';
import type { ExtractedOutline } from '@/lib/pdf';

/**
 * Reader sources held only in memory: a reload drops them and the source screens open empty
 * (lib/router.ts reduces their sub-screens to the source screen).
 */

interface PhotoSourceState {
  /** The compressed photo picked on the Photo screen. */
  blob: Blob | null;
  setBlob: (blob: Blob | null) => void;
}

export const usePhotoSource = create<PhotoSourceState>()((set) => ({
  blob: null,
  setBlob: (blob) => set({ blob }),
}));

/** The PDF just opened on the PDF screen: its pages are a Text on the server (`textId`); the
 *  parsed document and outline stay here for the chapter list and "Make cards". */
export interface PdfSource {
  name: string;
  textId: string;
  doc: PDFDocumentProxy;
  numPages: number;
  outline: ExtractedOutline;
  /** False for a scan: pdfjs found no embedded text. */
  textLayer: boolean;
  sourceTag: string;
}

interface PdfSourceState {
  pdf: PdfSource | null;
  /** Chapters picked on the chapter list, used by "Make cards". */
  chapterIds: string[];
  setPdf: (pdf: PdfSource) => void;
  setChapterIds: (ids: string[]) => void;
  clear: () => void;
}

export const usePdfSource = create<PdfSourceState>()((set) => ({
  pdf: null,
  chapterIds: [],
  setPdf: (pdf) => set({ pdf, chapterIds: [] }),
  setChapterIds: (chapterIds) => set({ chapterIds }),
  clear: () => set({ pdf: null, chapterIds: [] }),
}));
