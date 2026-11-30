import { useEffect, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, Camera, ImagePlus, Loader2, X } from 'lucide-react';
import { useQueryClient } from '@tanstack/react-query';
import { PAGES_PER_ADD_MAX } from 'shared';
import type { Text, TextPage } from 'shared';
import { cn } from '@/lib/utils';
import { useRouter } from '@/lib/router';
import { textsApi } from '@/lib/api/texts';
import { useCardDestination } from '@/hooks/useCardDestination';
import { Button } from '../ui/Button';
import { UploadStep } from '../photo/UploadStep';
import { useImageInput } from '../photo/useImageInput';
import { goToPage, showText, textCache } from './openText';
import { confirmRead, runReadJob } from './readJob';
import { usePhotoSource, type PickedPhoto } from './sourceStore';

const pages = (n: number) => `${n} page${n === 1 ? '' : 's'}`;
const calls = (n: number) => `${n} AI call${n === 1 ? '' : 's'}`;

/**
 * `/reader/photo`: a strip of photos (picked, compressed and kept on the device; free), then
 * what to do with them. "Read" is the one paid action here: it saves the photos as unread
 * pages (free), opens the Text, and reads them, one vision call per page, asking first above
 * CONFIRM_ABOVE_CALLS. With a target Text (`into`), the photos become new pages of it. The
 * card buttons (one photo only) open their own screens, which make no call until tapped.
 */
export function PhotoSource() {
  const { language } = useCardDestination();
  const queryClient = useQueryClient();
  const navigate = useRouter((s) => s.navigate);
  const photos = usePhotoSource((s) => s.photos);
  const into = usePhotoSource((s) => s.into);
  const add = usePhotoSource((s) => s.add);
  const busyRef = useRef(false);
  const [isBusy, setIsBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [zoomed, setZoomed] = useState<PickedPhoto | null>(null);

  const onRead = async () => {
    const n = photos.length;
    if (!n || !language || busyRef.current || !confirmRead(n)) return;
    busyRef.current = true;
    setIsBusy(true);
    setError(null);
    try {
      const blobs = photos.map((p) => p.blob);
      const { textId, added } = await savePages(blobs);
      usePhotoSource.getState().clear();
      void runReadJob(queryClient, textId, added);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      busyRef.current = false;
      setIsBusy(false);
    }
  };

  /** Free: the photos become unread pages (in requests of PAGES_PER_ADD_MAX), then the Text
   *  opens at the first of them. */
  const savePages = async (blobs: Blob[]): Promise<{ textId: string; added: TextPage[] }> => {
    const batches: Blob[][] = [];
    for (let i = 0; i < blobs.length; i += PAGES_PER_ADD_MAX) {
      batches.push(blobs.slice(i, i + PAGES_PER_ADD_MAX));
    }
    let text: Text | null = null;
    let textId = into?.textId ?? '';
    let after = into ? into.after : undefined;
    const added: TextPage[] = [];
    for (const batch of batches) {
      if (!textId) {
        text = await textsApi.createPhotos(language ?? '', batch);
        textId = text.id;
        added.push(...text.pages);
      } else {
        const fresh = await textsApi.addPhotoPages(textId, batch, after);
        textCache.insertPages(queryClient, textId, fresh, after);
        added.push(...fresh);
      }
      after = added[added.length - 1]?.id;
    }
    const first = added[0]?.id;
    if (text) {
      if (batches.length > 1) text = await textsApi.get(textId);
      showText(queryClient, text, first);
    } else if (first) {
      goToPage(queryClient, textId, first);
      navigate('/reader/read');
    }
    return { textId, added };
  };

  if (photos.length === 0) {
    return (
      <div className="max-w-3xl mx-auto">
        {into && (
          <p className="text-center text-sm text-muted-foreground">Pages for “{into.title}”</p>
        )}
        <UploadStep onImage={add} onError={setError} />
        <p className="min-h-10 text-center text-xs text-destructive" role="alert">
          {error}
        </p>
      </div>
    );
  }

  const n = photos.length;
  return (
    <div className="max-w-3xl mx-auto space-y-3">
      <div className="flex gap-2 overflow-x-auto pb-2">
        {photos.map((photo, i) => (
          <Thumb key={photo.id} photo={photo} index={i} last={i === n - 1} onZoom={setZoomed} />
        ))}
        <AddTile onImage={add} onError={setError} />
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" disabled={!language || isBusy} onClick={() => void onRead()}>
          {isBusy && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
          {into ? `Add ${pages(n)} to “${into.title}”` : `Read ${pages(n)}`} ({calls(n)})
        </Button>
        {!into && n === 1 && (
          <>
            <Button
              size="sm"
              variant="outline"
              disabled={isBusy}
              onClick={() => navigate('/reader/photo/words')}
            >
              Vocabulary list → cards
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={isBusy}
              onClick={() => navigate('/reader/photo/exercises')}
            >
              Fill-in-the-blanks → cards
            </Button>
          </>
        )}
        <Button
          size="sm"
          variant="ghost"
          disabled={isBusy}
          onClick={() => usePhotoSource.setState({ photos: [] })}
        >
          Clear
        </Button>
      </div>
      <p
        className={cn('min-h-10 text-xs', error ? 'text-destructive' : 'text-muted-foreground')}
        role={error ? 'alert' : undefined}
      >
        {error ?? (isBusy ? 'Saving…' : '')}
      </p>
      {zoomed && <Zoom photo={zoomed} onClose={() => setZoomed(null)} />}
    </div>
  );
}

function useObjectUrl(blob: Blob): string | null {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    const u = URL.createObjectURL(blob);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [blob]);
  return url;
}

function Thumb({
  photo,
  index,
  last,
  onZoom,
}: {
  photo: PickedPhoto;
  index: number;
  last: boolean;
  onZoom: (p: PickedPhoto) => void;
}) {
  const url = useObjectUrl(photo.blob);
  const { remove, shift } = usePhotoSource.getState();
  return (
    <div className="relative h-36 w-24 shrink-0 overflow-hidden rounded-md border border-border bg-card">
      {url && (
        <button type="button" className="h-full w-full" onClick={() => onZoom(photo)}>
          <img src={url} alt={`Page ${index + 1}`} className="h-full w-full object-cover" />
        </button>
      )}
      <span className="absolute left-1 top-1 rounded bg-background/80 px-1 text-xs">
        {index + 1}
      </span>
      <button
        type="button"
        aria-label={`Remove page ${index + 1}`}
        className="absolute right-1 top-1 rounded-full bg-background/80 p-0.5"
        onClick={() => remove(photo.id)}
      >
        <X className="h-4 w-4" />
      </button>
      <div className="absolute inset-x-0 bottom-0 flex justify-between bg-background/70">
        <button
          type="button"
          aria-label={`Move page ${index + 1} earlier`}
          className="p-1 disabled:opacity-30"
          disabled={index === 0}
          onClick={() => shift(photo.id, -1)}
        >
          <ChevronLeft className="h-4 w-4" />
        </button>
        <button
          type="button"
          aria-label={`Move page ${index + 1} later`}
          className="p-1 disabled:opacity-30"
          disabled={last}
          onClick={() => shift(photo.id, 1)}
        >
          <ChevronRight className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
}

/** The strip's last tile: another photo from the camera, or several from the gallery. */
function AddTile({
  onImage,
  onError,
}: {
  onImage: (b: Blob) => void;
  onError: (m: string) => void;
}) {
  const cameraRef = useRef<HTMLInputElement>(null);
  const galleryRef = useRef<HTMLInputElement>(null);
  const { handleFileSelect } = useImageInput(onImage, onError);
  return (
    <div className="flex h-36 w-24 shrink-0 flex-col gap-1 rounded-md border border-dashed border-border p-1">
      <input
        ref={cameraRef}
        type="file"
        accept="image/*"
        capture="environment"
        className="hidden"
        onChange={handleFileSelect}
      />
      <input
        ref={galleryRef}
        type="file"
        accept="image/*"
        multiple
        className="hidden"
        onChange={handleFileSelect}
      />
      <button
        type="button"
        className="flex flex-1 flex-col items-center justify-center gap-1 rounded bg-primary/10 text-xs"
        onClick={() => cameraRef.current?.click()}
      >
        <Camera className="h-5 w-5" />
        Photo
      </button>
      <button
        type="button"
        className="flex flex-1 flex-col items-center justify-center gap-1 rounded text-xs hover:bg-accent"
        onClick={() => galleryRef.current?.click()}
      >
        <ImagePlus className="h-5 w-5" />
        Gallery
      </button>
    </div>
  );
}

function Zoom({ photo, onClose }: { photo: PickedPhoto; onClose: () => void }) {
  const url = useObjectUrl(photo.blob);
  return (
    <button
      type="button"
      aria-label="Close photo"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4"
      onClick={onClose}
    >
      {url && <img src={url} alt="Photo" className="max-h-full max-w-full object-contain" />}
    </button>
  );
}
