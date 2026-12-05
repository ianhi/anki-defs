import imageCompression from 'browser-image-compression';

const COMPRESSION_OPTIONS = {
  maxWidthOrHeight: 1500,
  // The library's worker loads its own copy from a CDN, which the app's CSP blocks (and the app
  // never fetches third-party code); in the Android WebView the worker then never answers.
  useWebWorker: false,
  fileType: 'image/jpeg' as const,
};

/** Downscale and re-encode a photo as JPEG before upload (shared by every photo flow). */
export async function compressImage(file: File | Blob): Promise<Blob> {
  // imageCompression expects File; wrap Blob if needed
  const f = file instanceof File ? file : new File([file], 'paste.jpg', { type: file.type });
  return imageCompression(f, COMPRESSION_OPTIONS);
}
