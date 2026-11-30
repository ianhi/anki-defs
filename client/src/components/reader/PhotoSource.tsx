import { useEffect, useRef, useState } from 'react';
import { Loader2 } from 'lucide-react';
import { cn } from '@/lib/utils';
import { useRouter } from '@/lib/router';
import { useQueryClient } from '@tanstack/react-query';
import { textsApi } from '@/lib/api/texts';
import { Button } from '../ui/Button';
import { UploadStep } from '../photo/UploadStep';
import { showText } from './openText';
import { usePhotoSource } from './sourceStore';
import { useCardDestination } from '@/hooks/useCardDestination';

/** What the photo can become. The one without `to` is the vision call made on this screen. */
const PHOTO_ACTIONS: ReadonlyArray<{ label: string; hint: string; to?: string }> = [
  {
    label: 'Read it',
    hint: 'Turn the photo into text to read and tap words in. 1 AI call.',
  },
  {
    label: 'Vocabulary list → cards',
    hint: 'The photo is a list of words: pick which ones become cards. From 1 AI call.',
    to: '/reader/photo/words',
  },
  {
    label: 'Fill-in-the-blanks → cards',
    hint: 'The photo is a fill-in-the-blank exercise: each sentence becomes a cloze card. From 2 AI calls.',
    to: '/reader/photo/exercises',
  },
];

/**
 * `/reader/photo`: one picker (free, compressed on the device), then what to do with the
 * photo. Each button is one paid action and shows its cost: "Read it" is the single
 * vision call made here (never retried); it saves the page as a photo Text and opens it; the two card buttons open their own screens, which
 * make no call until their own button is tapped. The preview box and the status row have a
 * fixed height so nothing shifts.
 */
export function PhotoSource() {
  const { language } = useCardDestination();
  const queryClient = useQueryClient();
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
    if (!blob || !language || busyRef.current) return;
    busyRef.current = true;
    setIsBusy(true);
    setError(null);
    try {
      showText(queryClient, await textsApi.createPhoto(blob, language), 0);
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
      <div className="space-y-2">
        {PHOTO_ACTIONS.map((action) => (
          <div key={action.label} className="flex items-start gap-3">
            <Button
              size="sm"
              variant={action.to ? 'outline' : 'default'}
              className="w-44 shrink-0"
              disabled={action.to ? isBusy : !language || isBusy}
              onClick={() => (action.to ? navigate(action.to) : void onRead())}
            >
              {!action.to && isBusy && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              {action.label}
            </Button>
            <p className="pt-1.5 text-xs text-muted-foreground">{action.hint}</p>
          </div>
        ))}
        <Button size="sm" variant="ghost" disabled={isBusy} onClick={() => setBlob(null)}>
          Change photo
        </Button>
      </div>
      <p
        className={cn('min-h-10 text-xs', error ? 'text-destructive' : 'text-muted-foreground')}
        role={error ? 'alert' : undefined}
      >
        {error ?? (isBusy ? 'Reading…' : '')}
      </p>
    </div>
  );
}
