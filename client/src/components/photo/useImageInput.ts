import React, { useState, useCallback, useEffect } from 'react';
import { compressImage } from '@/lib/imageCompression';

/** Photos from a file input, a drop or (with `paste`) a pasted image, compressed on the device
 *  and handed to `onImage` one by one in order. */
export function useImageInput(
  onImage: (blob: Blob) => void,
  onError?: (msg: string) => void,
  { paste = true }: { paste?: boolean } = {}
) {
  const [isDragging, setIsDragging] = useState(false);
  // Photos being compressed: a camera photo takes seconds, so the screen says so at once.
  const [preparing, setPreparing] = useState(0);

  const handleFile = useCallback(
    async (file: File | Blob) => {
      setPreparing((n) => n + 1);
      try {
        const compressed = await compressImage(file);
        onImage(compressed);
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Failed to load image';
        onError?.(msg);
      } finally {
        setPreparing((n) => n - 1);
      }
    },
    [onImage, onError]
  );

  // Several files (a gallery pick) arrive in the order chosen. The input is cleared so the
  // same file can be picked again.
  const handleFileSelect = useCallback(
    async (e: React.ChangeEvent<HTMLInputElement>) => {
      const files = Array.from(e.target.files ?? []);
      e.target.value = '';
      for (const file of files) await handleFile(file);
    },
    [handleFile]
  );

  const handleDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      e.stopPropagation();
      setIsDragging(false);
      void (async () => {
        for (const file of Array.from(e.dataTransfer.files)) {
          if (file.type.startsWith('image/')) await handleFile(file);
        }
      })();
    },
    [handleFile]
  );

  const handleDragOver = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(true);
  }, []);

  const handleDragLeave = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);
  }, []);

  // Document-level paste listener so it works from any step
  useEffect(() => {
    if (!paste) return;
    const onPaste = (e: ClipboardEvent) => {
      const items = e.clipboardData?.items;
      if (!items) return;
      for (const item of items) {
        if (item.type.startsWith('image/')) {
          e.preventDefault();
          const blob = item.getAsFile();
          if (blob) handleFile(blob);
          return;
        }
      }
    };
    document.addEventListener('paste', onPaste);
    return () => document.removeEventListener('paste', onPaste);
  }, [handleFile, paste]);

  return {
    handleFileSelect,
    handleDrop,
    handleDragOver,
    handleDragLeave,
    isDragging,
    preparing,
  };
}
