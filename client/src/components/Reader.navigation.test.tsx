// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, cleanup, screen, fireEvent, waitFor } from '@testing-library/react';

const transcribeMock = vi.fn();
vi.mock('@/lib/api/reader', () => ({
  readerApi: { transcribe: (...a: unknown[]) => transcribeMock(...a) },
}));
vi.mock('@/lib/imageCompression', () => ({ compressImage: (f: Blob) => Promise.resolve(f) }));
vi.mock('@/lib/api/story', () => ({
  STORIES_QUERY_KEY: ['reader', 'stories'],
  storyApi: { stream: vi.fn(), list: () => Promise.resolve([]), get: vi.fn(), delete: vi.fn() },
}));
vi.mock('@/lib/api/chat', () => ({ translateApi: { passage: vi.fn() }, chatApi: {} }));
vi.mock('@/lib/api/anki', () => ({ ankiApi: {} }));
vi.mock('@/hooks/useSettings', () => ({
  useSettingsStore: (sel: (s: unknown) => unknown) =>
    sel({
      settings: { defaultDeck: 'D', leftHanded: false, storyTargetKnownPct: 90, storyLevel: 'A2' },
      resolveActiveLanguage: () => 'en',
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
  transcribeMock.mockReset();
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
  it('calls transcribe only on tap (once per tap), then opens the text for review', async () => {
    transcribeMock.mockResolvedValue({ text: 'Hello world' });
    render(<Reader />, { wrapper: QueryWrapper });
    const read = await pickPhoto();
    await new Promise((r) => setTimeout(r, 20));
    expect(transcribeMock).not.toHaveBeenCalled();

    fireEvent.click(read);
    fireEvent.click(read);
    await waitFor(() => expect(useRouter.getState().path).toBe('/reader/paste'));
    expect(transcribeMock).toHaveBeenCalledTimes(1);
    expect(transcribeMock.mock.calls[0]![1]).toBe('D');
    expect(useReaderStore.getState().passage).toBe('Hello world');
  });

  it('shows a message for empty text and does not retry', async () => {
    transcribeMock.mockResolvedValue({ text: '  ' });
    render(<Reader />, { wrapper: QueryWrapper });
    fireEvent.click(await pickPhoto());
    await screen.findByText(/no text found/i);
    await new Promise((r) => setTimeout(r, 20));
    expect(transcribeMock).toHaveBeenCalledTimes(1);
    expect(useRouter.getState().path).toBe('/reader/photo');
  });
});
