import { useRef } from 'react';
import { useImageInput } from './useImageInput';

/**
 * One hidden file input for photos: `takePhoto` opens the camera (one shot), `pickPhotos` the
 * gallery (several at once). Render `input` once; every photo goes to `onImage` compressed.
 */
export function usePhotoPicker(
  onImage: (blob: Blob) => void,
  onError?: (msg: string) => void,
  options?: { paste?: boolean }
) {
  const ref = useRef<HTMLInputElement>(null);
  const image = useImageInput(onImage, onError, options);
  const open = (camera: boolean) => {
    const input = ref.current;
    if (!input) return;
    if (camera) input.setAttribute('capture', 'environment');
    else input.removeAttribute('capture');
    input.click();
  };
  return {
    ...image,
    input: (
      <input
        ref={ref}
        type="file"
        accept="image/*"
        multiple
        onChange={image.handleFileSelect}
        className="hidden"
      />
    ),
    takePhoto: () => open(true),
    pickPhotos: () => open(false),
  };
}
