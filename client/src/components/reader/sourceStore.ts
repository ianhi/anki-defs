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

export interface PdfSource {
  name: string;
  /** SHA-256 hex of the file bytes: the key of its saved page transcriptions. */
  hash: string;
  doc: PDFDocumentProxy;
  numPages: number;
  outline: ExtractedOutline;
  /** False for a scan: pdfjs found no embedded text, so it is read page by page. */
  textLayer: boolean;
  sourceTag: string;
}

/** What the Reader is showing from the PDF, so Previous/Next can move within it. */
export type PdfReading =
  | { kind: 'section'; sectionIds: string[]; index: number; passage: string }
  | { kind: 'page'; index: number; passage: string };

interface PdfSourceState {
  pdf: PdfSource | null;
  /** `chapters` for a PDF with text and chapters; `pages` otherwise (or by choice). */
  mode: 'chapters' | 'pages';
  /** Chapters picked on the chapter list, used by "Make cards". */
  chapterIds: string[];
  /** Transcribed pages (saved on the server), by 1-based page number. */
  pageTexts: Record<number, string>;
  /** The page shown on the page screen (1-based). */
  page: number;
  reading: PdfReading | null;
  setPdf: (pdf: PdfSource, mode: 'chapters' | 'pages') => void;
  setMode: (mode: 'chapters' | 'pages') => void;
  setChapterIds: (ids: string[]) => void;
  setPageTexts: (texts: Record<number, string>) => void;
  addPageText: (page: number, text: string) => void;
  setPage: (page: number) => void;
  setReading: (reading: PdfReading | null) => void;
  clear: () => void;
}

const EMPTY = {
  pdf: null,
  mode: 'chapters' as const,
  chapterIds: [] as string[],
  pageTexts: {} as Record<number, string>,
  page: 1,
  reading: null,
};

export const usePdfSource = create<PdfSourceState>()((set) => ({
  ...EMPTY,
  setPdf: (pdf, mode) => set({ ...EMPTY, pdf, mode }),
  setMode: (mode) => set({ mode }),
  setChapterIds: (chapterIds) => set({ chapterIds }),
  setPageTexts: (pageTexts) => set({ pageTexts }),
  addPageText: (page, text) => set((s) => ({ pageTexts: { ...s.pageTexts, [page]: text } })),
  setPage: (page) => set({ page }),
  setReading: (reading) => set({ reading }),
  clear: () => set(EMPTY),
}));
