import { useEffect, useRef, useState } from 'react';
import type { ChangeEvent } from 'react';
import { Camera, Loader2, ScanText } from 'lucide-react';
import { cn } from '@/lib/utils';
import { readerApi } from '@/lib/api/reader';
import { compressImage } from '@/lib/imageCompression';
import { useSettingsStore } from '@/hooks/useSettings';
import { Button } from '../ui/Button';
import { useReaderStore } from './readerStore';

/**
 * "Photo of a page" sub-view. Picking a photo is free; the single paid vision call runs
 * only from the "Read this page" button (one call per tap, never retried). The preview box
 * and the status row are always rendered at fixed height so nothing shifts.
 */
export function PhotoPassage() {
  const defaultDeck = useSettingsStore((s) => s.settings.defaultDeck);
  const setView = useReaderStore((s) => s.setView);
  const loadTranscription = useReaderStore((s) => s.loadTranscription);
  const inputRef = useRef<HTMLInputElement>(null);
  const busyRef = useRef(false);
  const [blob, setBlob] = useState<Blob | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [isBusy, setIsBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!blob) return;
    const url = URL.createObjectURL(blob);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [blob]);

  const onPick = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    setError(null);
    try {
      setBlob(await compressImage(file));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load image');
    }
  };

  const onRead = async () => {
    if (!blob || !defaultDeck || busyRef.current) return;
    busyRef.current = true;
    setIsBusy(true);
    setError(null);
    try {
      const { text } = await readerApi.transcribe(blob, defaultDeck);
      if (!text.trim()) {
        setError('No text found in this photo. Try a clearer, closer picture.');
        return;
      }
      loadTranscription(text);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      busyRef.current = false;
      setIsBusy(false);
    }
  };

  return (
    <div className="max-w-3xl mx-auto space-y-3">
      <input
        ref={inputRef}
        type="file"
        accept="image/*"
        capture="environment"
        onChange={(e) => void onPick(e)}
        className="hidden"
        aria-label="Photo of a page"
      />
      <div className="flex h-72 items-center justify-center overflow-hidden rounded-md border border-dashed border-border bg-card">
        {previewUrl && blob ? (
          <img src={previewUrl} alt="Page preview" className="h-full w-full object-contain" />
        ) : (
          <p className="px-4 text-center text-sm text-muted-foreground">
            Take or choose a photo of a page in your target language.
          </p>
        )}
      </div>
      <div className="flex items-center justify-between gap-3">
        <Button
          variant="outline"
          size="sm"
          disabled={isBusy}
          onClick={() => inputRef.current?.click()}
        >
          <Camera className="mr-2 h-4 w-4" />
          {blob ? 'Change photo' : 'Take photo'}
        </Button>
        <div className="flex items-center gap-3">
          <span className="text-xs text-muted-foreground">1 AI call</span>
          <Button
            size="sm"
            disabled={!blob || !defaultDeck || isBusy}
            onClick={() => void onRead()}
          >
            {isBusy ? (
              <Loader2 className="mr-2 h-4 w-4 animate-spin" />
            ) : (
              <ScanText className="mr-2 h-4 w-4" />
            )}
            Read this page
          </Button>
        </div>
      </div>
      <p
        className={cn('min-h-10 text-xs', error ? 'text-destructive' : 'text-muted-foreground')}
        role={error ? 'alert' : undefined}
      >
        {error ?? (isBusy ? 'Reading the page, this takes a few seconds…' : '')}
      </p>
      <div>
        <Button variant="ghost" size="sm" onClick={() => setView('home')}>
          Back
        </Button>
      </div>
    </div>
  );
}
