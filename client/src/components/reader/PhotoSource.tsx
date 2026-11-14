import { useEffect, useRef, useState } from 'react';
import { Loader2 } from 'lucide-react';
import { cn } from '@/lib/utils';
import { useRouter } from '@/lib/router';
import { readerApi } from '@/lib/api/reader';
import { useSettingsStore } from '@/hooks/useSettings';
import { Button } from '../ui/Button';
import { UploadStep } from '../photo/UploadStep';
import { useReaderStore } from './readerStore';
import { usePhotoSource } from './sourceStore';

/**
 * `/reader/photo`: one picker (free, compressed on the device), then what to do with the
 * photo. Each button is one paid action and shows its cost: "Read this page" is the single
 * vision call made here (never retried); the two card buttons open their own screens, which
 * make no call until their own button is tapped. The preview box and the status row have a
 * fixed height so nothing shifts.
 */
export function PhotoSource() {
  const defaultDeck = useSettingsStore((s) => s.settings.defaultDeck);
  const loadTranscription = useReaderStore((s) => s.loadTranscription);
  const navigate = useRouter((s) => s.navigate);
  const blob = usePhotoSource((s) => s.blob);
  const setBlob = usePhotoSource((s) => s.setBlob);
  const busyRef = useRef(false);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [isBusy, setIsBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!blob) {
      setPreviewUrl(null);
      return;
    }
    const url = URL.createObjectURL(blob);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [blob]);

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
      navigate('/reader/paste');
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      busyRef.current = false;
      setIsBusy(false);
    }
  };

  if (!blob) {
    return (
      <div className="max-w-3xl mx-auto">
        <UploadStep
          onImage={(b) => {
            setError(null);
            setBlob(b);
          }}
          onError={setError}
        />
        <p className="min-h-10 text-center text-xs text-destructive" role="alert">
          {error}
        </p>
      </div>
    );
  }

  return (
    <div className="max-w-3xl mx-auto space-y-3">
      <div className="flex h-72 items-center justify-center overflow-hidden rounded-md border border-dashed border-border bg-card">
        {previewUrl && (
          <img src={previewUrl} alt="Photo preview" className="h-full w-full object-contain" />
        )}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" disabled={!defaultDeck || isBusy} onClick={() => void onRead()}>
          {isBusy && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
          Read this page (1 AI call)
        </Button>
        <Button
          size="sm"
          variant="outline"
          disabled={isBusy}
          onClick={() => navigate('/reader/photo/words')}
        >
          Cards from a word list (from 1 AI call)
        </Button>
        <Button
          size="sm"
          variant="outline"
          disabled={isBusy}
          onClick={() => navigate('/reader/photo/exercises')}
        >
          Cards from exercises (from 2 AI calls)
        </Button>
        <Button size="sm" variant="ghost" disabled={isBusy} onClick={() => setBlob(null)}>
          Change photo
        </Button>
      </div>
      <p className="text-xs text-muted-foreground">
        The card screens ask the AI only when you tap their own button.
      </p>
      <p
        className={cn('min-h-10 text-xs', error ? 'text-destructive' : 'text-muted-foreground')}
        role={error ? 'alert' : undefined}
      >
        {error ?? (isBusy ? 'Reading the page, this takes a few seconds…' : '')}
      </p>
    </div>
  );
}
