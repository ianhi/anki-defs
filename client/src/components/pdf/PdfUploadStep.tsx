import { useState, useRef } from 'react';
import { Button } from '../ui/Button';
import { loadPdf, extractOutline, hasTextLayer, pdfFileHash } from '@/lib/pdf';
import { readerApi } from '@/lib/api/reader';
import { useSettingsStore } from '@/hooks/useSettings';
import { usePdfSource } from '../reader/sourceStore';

function filenameSlug(name: string): string {
  return name
    .replace(/\.pdf$/i, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '')
    .slice(0, 40);
}

/** Picking a PDF is free: the text, the outline and the file hash all come from the device;
 *  the only request is the free list of pages already transcribed for this PDF. */
export function PdfUploadStep() {
  const deck = useSettingsStore((s) => s.settings.defaultDeck);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [progress, setProgress] = useState<string>('');
  const inputRef = useRef<HTMLInputElement>(null);

  const handleFile = async (file: File) => {
    setError(null);
    setLoading(true);
    try {
      setProgress('Loading PDF…');
      const loaded = await loadPdf(file);
      setProgress(`Reading ${loaded.numPages} pages…`);
      const outline = await extractOutline(loaded);
      const hash = await pdfFileHash(file);
      const textLayer = hasTextLayer(outline);
      const { setPdf, setPageTexts } = usePdfSource.getState();
      setPdf(
        {
          name: file.name,
          hash,
          doc: loaded.doc,
          numPages: loaded.numPages,
          outline,
          textLayer,
          sourceTag: `pdf:${filenameSlug(file.name)}`,
        },
        textLayer && outline.chapters.length > 0 ? 'chapters' : 'pages'
      );
      if (deck) {
        setProgress('Looking for pages read before…');
        try {
          const { pages } = await readerApi.pdfPages(hash, deck);
          setPageTexts(Object.fromEntries(pages.map((p) => [p.page, p.text])));
        } catch {
          // The list is a convenience: without it every page shows its own button.
        }
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load PDF');
    } finally {
      setLoading(false);
      setProgress('');
    }
  };

  return (
    <div className="max-w-lg mx-auto space-y-4">
      <p className="text-sm text-muted-foreground">
        Choose a PDF. A PDF with text is read for free, chapter by chapter. A scanned PDF is read
        page by page: each page costs 1 AI call, only when you tap it, and is saved so it is never
        paid for twice.
      </p>
      <input
        ref={inputRef}
        type="file"
        accept="application/pdf"
        className="hidden"
        onChange={(e) => {
          const f = e.target.files?.[0];
          e.target.value = '';
          if (f) void handleFile(f);
        }}
      />
      <Button onClick={() => inputRef.current?.click()} disabled={loading}>
        {loading ? 'Working…' : 'Choose PDF'}
      </Button>
      <div className="min-h-10">
        {progress && (
          <div className="flex items-center gap-2">
            <div className="h-4 w-4 border-2 border-primary border-t-transparent rounded-full animate-spin" />
            <p className="text-sm text-muted-foreground">{progress}</p>
          </div>
        )}
        {error && <p className="text-sm text-destructive">{error}</p>}
      </div>
    </div>
  );
}
