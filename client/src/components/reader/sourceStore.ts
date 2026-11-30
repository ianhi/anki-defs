import { create } from 'zustand';
import { generateId } from '@/lib/utils';
import type { PDFDocumentProxy } from 'pdfjs-dist/types/src/display/api';
import type { ExtractedOutline } from '@/lib/pdf';

/**
 * Reader sources held only in memory: a reload drops them and the source screens open empty
 * (lib/router.ts reduces their sub-screens to the source screen).
 */

export interface PickedPhoto {
  id: string;
  blob: Blob;
}

/** Where the picked photos go: a new Text, or new pages of a Text after page `after`. */
export interface PhotoTarget {
  textId: string;
  title: string;
  after: string | null;
}

interface PhotoSourceState {
  /** The photos picked on the Photo screen, compressed on the device, in page order. */
  photos: PickedPhoto[];
  into: PhotoTarget | null;
  add: (blob: Blob) => void;
  remove: (id: string) => void;
  /** Move a photo one place earlier (-1) or later (+1). */
  shift: (id: string, by: -1 | 1) => void;
  /** Start the Photo screen on a new Text (null) or on new pages of a Text. */
  start: (into: PhotoTarget | null) => void;
  clear: () => void;
}

export const usePhotoSource = create<PhotoSourceState>()((set) => ({
  photos: [],
  into: null,
  add: (blob) => set((s) => ({ photos: [...s.photos, { id: generateId(), blob }] })),
  remove: (id) => set((s) => ({ photos: s.photos.filter((p) => p.id !== id) })),
  shift: (id, by) =>
    set((s) => {
      const i = s.photos.findIndex((p) => p.id === id);
      const j = i + by;
      if (i < 0 || j < 0 || j >= s.photos.length) return s;
      const photos = [...s.photos];
      const [moved] = photos.splice(i, 1);
      if (moved) photos.splice(j, 0, moved);
      return { photos };
    }),
  start: (into) =>
    set((s) =>
      s.into?.textId === into?.textId && s.into?.after === into?.after ? s : { photos: [], into }
    ),
  clear: () => set({ photos: [], into: null }),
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
