import { useState, useRef } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Button } from '../ui/Button';
import { loadPdf, extractOutline, hasTextLayer } from '@/lib/pdf';
import { TEXTS_QUERY_KEY, textQueryKey, textsApi } from '@/lib/api/texts';
import { useDeckScript } from '../reader/useDeckScript';
import { usePdfSource } from '../reader/sourceStore';
import { embeddedPages } from './embeddedPages';

function filenameSlug(name: string): string {
  return name
    .replace(/\.pdf$/i, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '')
    .slice(0, 40);
}

/** Picking a PDF is free: the text and the outline come from the device, and the server
 *  keeps the file and its pages as a Text (the same file again finds that Text). */
export function PdfUploadStep() {
  const { deck, script } = useDeckScript();
  const queryClient = useQueryClient();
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
      const textLayer = hasTextLayer(outline);
      setProgress('Saving…');
      const text = await textsApi.createPdf(
        file,
        deck,
        embeddedPages(outline, loaded.numPages, script),
        textLayer
      );
      queryClient.setQueryData(textQueryKey(text.id), text);
      void queryClient.invalidateQueries({ queryKey: TEXTS_QUERY_KEY });
      usePdfSource.getState().setPdf({
        name: file.name,
        textId: text.id,
        doc: loaded.doc,
        numPages: loaded.numPages,
        outline,
        textLayer,
        sourceTag: `pdf:${filenameSlug(file.name)}`,
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load PDF');
    } finally {
      setLoading(false);
      setProgress('');
    }
  };

  return (
    <div className="max-w-lg mx-auto space-y-4">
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
      <Button onClick={() => inputRef.current?.click()} disabled={loading || !deck}>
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
