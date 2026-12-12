import { describe, expect, it } from 'vitest';
import { jpegHeader } from './imageCompression';

/** A minimal JPEG: SOI, optional APP1, a JFIF APP0, then SOF0 with the size. */
function jpeg(width: number, height: number, exif = false): Uint8Array {
  const app0 = [0xff, 0xe0, 0x00, 0x04, 0x4a, 0x46];
  const app1 = exif ? [0xff, 0xe1, 0x00, 0x04, 0x45, 0x78] : [];
  const sof = [0xff, 0xc0, 0x00, 0x0b, 0x08, height >> 8, height & 255, width >> 8, width & 255, 3];
  return new Uint8Array([0xff, 0xd8, ...app1, ...app0, ...sof]);
}

describe('jpegHeader', () => {
  it('reads the size after other segments', () => {
    expect(jpegHeader(jpeg(1500, 1129))).toEqual({ width: 1500, height: 1129, exif: false });
  });
  it('notes EXIF, which may rotate the photo', () => {
    expect(jpegHeader(jpeg(1129, 1500, true))?.exif).toBe(true);
  });
  it('refuses anything that is not a JPEG or is cut short', () => {
    expect(jpegHeader(new Uint8Array([0x89, 0x50, 0x4e, 0x47]))).toBeNull();
    expect(jpegHeader(jpeg(1500, 1129).slice(0, 12))).toBeNull();
  });
});
