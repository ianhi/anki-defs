import type { Text, TextPage } from 'shared';

/** Test fixture: a page (read, pasted) with overrides. */
export function makePage(overrides: Partial<TextPage> = {}): TextPage {
  return {
    id: 'p1',
    content: 'One two. Three four.',
    origin: 'paste',
    revision: 1,
    hasImage: false,
    translation: null,
    ...overrides,
  };
}

/** Test fixture: a one-page pasted Text with overrides. */
export function makeText(overrides: Partial<Text> = {}): Text {
  return {
    id: 't1',
    language: 'en',
    title: 'One two.',
    kind: 'notes',
    lastPageId: null,
    createdAt: 1,
    updatedAt: 1,
    pages: [makePage()],
    marks: [],
    recordings: [],
    ...overrides,
  };
}
