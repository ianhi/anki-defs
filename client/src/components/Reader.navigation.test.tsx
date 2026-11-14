// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, cleanup, screen, fireEvent, waitFor } from '@testing-library/react';

const createPhotoMock = vi.fn();
vi.mock('@/lib/api/texts', () => ({
  TEXTS_QUERY_KEY: ['reader', 'texts'],
  textQueryKey: (id: string) => ['reader', 'text', id],
  textsApi: {
    createPhoto: (...a: unknown[]) => createPhotoMock(...a),
    list: () => Promise.resolve([]),
    get: vi.fn(),
    update: vi.fn(),
    delete: vi.fn(),
    writeStory: vi.fn(),
  },
}));
vi.mock('@/lib/imageCompression', () => ({ compressImage: (f: Blob) => Promise.resolve(f) }));
vi.mock('@/lib/api/chat', () => ({ translateApi: { passage: vi.fn() }, chatApi: {} }));
vi.mock('@/lib/api/anki', () => ({ ankiApi: {} }));
vi.mock('@/hooks/useSettings', () => ({
  useSettingsStore: (sel: (s: unknown) => unknown) =>
    sel({
      settings: {
        languages: [{ code: 'en', chatDeck: 'D' }],
        activeLanguage: 'en',
        leftHanded: false,
        storyTargetKnownPct: 90,
        storyLevel: 'A2',
      },
    }),
}));
vi.mock('@/hooks/useSessionCards', () => ({
  useSessionCards: () => ({ cards: [], pendingQueue: [], getWordsByLemma: () => new Map() }),
}));
vi.mock('@/hooks/useAnki', () => ({
  useLanguages: () => ({ data: [] }),
  useDecks: () => ({ data: ['D'] }),
}));
vi.mock('@/hooks/useCircuitStatus', () => ({ useRefreshCircuit: () => () => {} }));
vi.mock('./CardPreview', () => ({ CardPreview: () => null }));

import { Reader } from './Reader';
import { useReaderStore } from './reader/readerStore';
import { usePhotoSource } from './reader/sourceStore';
import { initRouter, useRouter } from '@/lib/router';
import { ROUTE_STORAGE_KEY } from '@/lib/storage-keys';

let stopRouter = () => {};
import { QueryWrapper } from './reader/testUtils';

beforeEach(() => {
  useReaderStore.getState().reset();
  usePhotoSource.getState().setBlob(null);
  localStorage.removeItem(ROUTE_STORAGE_KEY);
  window.history.replaceState(null, '', '/');
  stopRouter = initRouter();
  useRouter.getState().navigate('/reader');
  URL.createObjectURL = () => 'blob:x';
  URL.revokeObjectURL = () => {};
});

afterEach(() => {
  stopRouter();
  cleanup();
  createPhotoMock.mockReset();
});

async function pickPhoto() {
  fireEvent.click(screen.getByRole('button', { name: /^photo/i }));
  const input = document.querySelector('input[type="file"]') as HTMLInputElement;
  fireEvent.change(input, {
    target: { files: [new File(['x'], 'p.jpg', { type: 'image/jpeg' })] },
  });
  const read = (await screen.findByRole('button', {
    name: /read this page/i,
  })) as HTMLButtonElement;
  await waitFor(() => expect(read.disabled).toBe(false));
  return read;
}

describe('Photo screen', () => {
  it('calls the vision route only on tap (once per tap), then opens the saved text', async () => {
    createPhotoMock.mockResolvedValue({
      id: 't1',
      source: 'photo',
      position: 0,
      pages: [{ index: 0, content: 'Hello world' }],
    });
    render(<Reader />, { wrapper: QueryWrapper });
    const read = await pickPhoto();
    await new Promise((r) => setTimeout(r, 20));
    expect(createPhotoMock).not.toHaveBeenCalled();

    fireEvent.click(read);
    fireEvent.click(read);
    await waitFor(() => expect(useRouter.getState().path).toBe('/reader/read'));
    expect(createPhotoMock).toHaveBeenCalledTimes(1);
    expect(createPhotoMock.mock.calls[0]![1]).toBe('en');
    expect(useReaderStore.getState().textId).toBe('t1');
  });

  it('shows the server message when no text is found and does not retry', async () => {
    createPhotoMock.mockRejectedValue(new Error('No text found'));
    render(<Reader />, { wrapper: QueryWrapper });
    fireEvent.click(await pickPhoto());
    await screen.findByText(/no text found/i);
    await new Promise((r) => setTimeout(r, 20));
    expect(createPhotoMock).toHaveBeenCalledTimes(1);
    expect(useRouter.getState().path).toBe('/reader/photo');
  });
});
