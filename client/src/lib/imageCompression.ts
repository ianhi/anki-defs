import imageCompression from 'browser-image-compression';
import limits from '../../../shared/data/limits.json' with { type: 'json' };

const MAX_SIDE = limits.photo.maxSide;

const COMPRESSION_OPTIONS = {
  maxWidthOrHeight: MAX_SIDE,
  // The library's worker loads its own copy from a CDN, which the app's CSP blocks (and the app
  // never fetches third-party code); in the Android WebView the worker then never answers.
  useWebWorker: false,
  fileType: 'image/jpeg' as const,
};

/** A JPEG's pixel size and whether it carries EXIF (which may rotate it), read from its header
 *  without decoding; null for anything that is not a well-formed JPEG. */
export function jpegHeader(
  bytes: Uint8Array
): { width: number; height: number; exif: boolean } | null {
  if (bytes[0] !== 0xff || bytes[1] !== 0xd8) return null;
  let exif = false;
  let at = 2;
  while (at + 4 <= bytes.length) {
    if (bytes[at] !== 0xff) return null;
    const marker = bytes[at + 1]!;
    if (marker === 0xff) {
      at += 1; // fill byte
      continue;
    }
    const length = (bytes[at + 2]! << 8) | bytes[at + 3]!;
    if (length < 2) return null;
    if (marker === 0xe1) exif = true;
    // SOF0..SOF15, except DHT (C4), JPG (C8) and DAC (CC): height then width.
    if (marker >= 0xc0 && marker <= 0xcf && marker !== 0xc4 && marker !== 0xc8 && marker !== 0xcc) {
      if (at + 9 > bytes.length) return null;
      const height = (bytes[at + 5]! << 8) | bytes[at + 6]!;
      const width = (bytes[at + 7]! << 8) | bytes[at + 8]!;
      return { width, height, exif };
    }
    at += 2 + length;
  }
  return null;
}

/** The header bytes a JPEG's size is read from; EXIF (with a thumbnail) is at most 64 KB. */
const HEADER_BYTES = 256 * 1024;

/**
 * Downscale and re-encode a photo as JPEG before upload (shared by every photo flow). A JPEG that
 * is already small enough and upright (no EXIF) is used as it is: the Android app shrinks photos
 * natively before the page sees them, and re-encoding those again is slow in the WebView.
 */
export async function compressImage(file: File | Blob): Promise<Blob> {
  if (file.type === 'image/jpeg') {
    const header = jpegHeader(new Uint8Array(await file.slice(0, HEADER_BYTES).arrayBuffer()));
    if (header && !header.exif && Math.max(header.width, header.height) <= MAX_SIDE) return file;
  }
  // imageCompression expects File; wrap Blob if needed
  const f = file instanceof File ? file : new File([file], 'paste.jpg', { type: file.type });
  const started = performance.now();
  const out = await imageCompression(f, COMPRESSION_OPTIONS);
  // Lands in the Android log (and so in its debug report): where a slow photo spends its time.
  console.info(
    `Photo compressed ${Math.round(f.size / 1024)} KB -> ${Math.round(out.size / 1024)} KB in ${Math.round(performance.now() - started)} ms`
  );
  return out;
}
