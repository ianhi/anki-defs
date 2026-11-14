/** Tags for cards made in the Reader: they name the Text the card came from. */

/** Tag marking every card made in the Reader. */
export const READER_TAG = 'reader';

/** Longest slug kept, in characters (a tag is one Anki tag, not a sentence). */
const MAX_SLUG_CHARS = 60;

/**
 * A title as an Anki tag part: letters, marks (Bangla vowel signs), digits and joiners
 * kept in their own script and lowercased; every other run (spaces, punctuation, `::`)
 * becomes one `-`. Anki splits tags on whitespace and on `::`, so neither survives.
 */
export function titleSlug(title: string): string {
  const slug = title
    .normalize('NFC')
    .toLowerCase()
    .replace(/[^\p{L}\p{M}\p{N}‌‍]+/gu, '-')
    .replace(/^-+|-+$/g, '');
  return Array.from(slug).slice(0, MAX_SLUG_CHARS).join('').replace(/-+$/, '');
}

/** `reader` plus `text::<slug>` for the Text (no text tag when the title has no slug). */
export function readerTags(title: string | null): string[] {
  const slug = title ? titleSlug(title) : '';
  return slug ? [READER_TAG, `text::${slug}`] : [READER_TAG];
}

/** Tags for a new note: `auto-generated`, the destination's, then any extras, without repeats. */
export function noteTags(destinationTags: string[], extra: string[] = []): string[] {
  return [...new Set(['auto-generated', ...destinationTags, ...extra])];
}
