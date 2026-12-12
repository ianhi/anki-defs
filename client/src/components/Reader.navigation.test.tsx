// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, cleanup, screen, fireEvent, waitFor } from '@testing-library/react';

const createPhotosMock = vi.fn();
const readPagesMock = vi.fn();
vi.mock('@/lib/api/texts', () => ({
  TEXTS_QUERY_KEY: ['reader', 'texts'],
  textQueryKey: (id: string) => ['reader', 'text', id],
  textsApi: {
    createPhotos: (...a: unknown[]) => createPhotosMock(...a),
    readPages: (...a: unknown[]) => readPagesMock(...a),
    list: () => Promise.resolve([]),
    get: vi.fn(),
    update: () => Promise.resolve({ id: 't1' }),
    delete: vi.fn(),
    writeStory: vi.fn(),
    pageImageUrl: () => 'blob:page',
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
  usePlatform: () => 'web',
}));
vi.mock('@/hooks/useCircuitStatus', () => ({ useRefreshCircuit: () => () => {} }));
vi.mock('./CardPreview', () => ({ CardPreview: () => null }));

import { Reader } from './Reader';
import { useReaderStore } from './reader/readerStore';
import { usePhotoSource } from './reader/sourceStore';
import { useReadJob } from './reader/readJob';
import { initRouter, useRouter } from '@/lib/router';
import { ROUTE_STORAGE_KEY } from '@/lib/storage-keys';

let stopRouter = () => {};
import { QueryWrapper } from './reader/testUtils';

const photoPage = (id: string) => ({
  id,
  content: null,
  origin: 'photo',
  revision: 1,
  hasImage: true,
});

function photoText(n: number) {
  return {
    id: 't1',
    kind: 'notes',
    language: 'en',
    title: 'Untitled',
    lastPageId: null,
    pages: Array.from({ length: n }, (_, i) => photoPage(`p${i + 1}`)),
    marks: [],
    recordings: [],
    createdAt: 1,
    updatedAt: 1,
  };
}

/** A read job that reads every page it is given, or never ends (`hang`) until aborted. */
function readJob({ hang = false } = {}) {
  readPagesMock.mockImplementation(async function* (
    _id: string,
    body: { pageIds: string[] },
    signal: AbortSignal
  ) {
    if (hang) {
      await new Promise<void>((resolve) => signal.addEventListener('abort', () => resolve()));
      return;
    }
    for (const id of body.pageIds) {
      yield {
        type: 'page_read',
        data: { ...photoPage(id), content: `Text of ${id}`, revision: 2 },
      };
    }
    yield { type: 'done', data: null };
  });
}

beforeEach(() => {
  useReaderStore.getState().reset();
  usePhotoSource.getState().clear();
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
  createPhotosMock.mockReset();
  readPagesMock.mockReset();
  vi.restoreAllMocks();
});

async function pickPhotos(n: number) {
  fireEvent.click(screen.getByRole('button', { name: /^photo/i }));
  const input = document.querySelector('input[type="file"]') as HTMLInputElement;
  const files = Array.from(
    { length: n },
    (_, i) => new File([`${i}`], `p${i}.jpg`, { type: 'image/jpeg' })
  );
  fireEvent.change(input, { target: { files } });
  const read = (await screen.findByRole('button', {
    name: new RegExp(`^read ${n} pages? \\(${n} ai calls?\\)$`, 'i'),
  })) as HTMLButtonElement;
  await waitFor(() => expect(read.disabled).toBe(false));
  return read;
}

describe('Photo screen', () => {
  it('saves the photos and reads each page once, only on a tap', async () => {
    createPhotosMock.mockResolvedValue(photoText(2));
    readJob();
    render(<Reader />, { wrapper: QueryWrapper });
    const read = await pickPhotos(2);
    await new Promise((r) => setTimeout(r, 20));
    expect(createPhotosMock).not.toHaveBeenCalled();
    expect(readPagesMock).not.toHaveBeenCalled();

    fireEvent.click(read);
    fireEvent.click(read);
    await waitFor(() => expect(useRouter.getState().path).toBe('/reader/read'));
    await waitFor(() => expect(readPagesMock).toHaveBeenCalledTimes(1));
    expect(createPhotosMock).toHaveBeenCalledTimes(1);
    expect(createPhotosMock.mock.calls[0]![0]).toBe('en');
    expect(readPagesMock.mock.calls[0]![1]).toEqual({ pageIds: ['p1', 'p2'], confirmedCalls: 2 });
    expect(useReaderStore.getState().textId).toBe('t1');
    expect(await screen.findByRole('button', { name: 'p1' })).toBeTruthy(); // page 1, read
  });

  it('asks before reading more than five pages, and a no spends and saves nothing', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    render(<Reader />, { wrapper: QueryWrapper });
    fireEvent.click(await pickPhotos(6));
    await new Promise((r) => setTimeout(r, 20));

    expect(confirm).toHaveBeenCalledWith('Read 6 pages (6 AI calls)?');
    expect(createPhotosMock).not.toHaveBeenCalled();
    expect(readPagesMock).not.toHaveBeenCalled();
    expect(useRouter.getState().path).toBe('/reader/photo');
  });

  it('a failed read shows the message and is not retried', async () => {
    createPhotosMock.mockResolvedValue(photoText(1));
    readPagesMock.mockImplementation(async function* () {
      yield { type: 'error', data: 'Upstream is down' };
    });
    render(<Reader />, { wrapper: QueryWrapper });
    fireEvent.click(await pickPhotos(1));
    await screen.findByText('Upstream is down');
    await new Promise((r) => setTimeout(r, 20));
    expect(readPagesMock).toHaveBeenCalledTimes(1);
  });

  it('leaving the Text stops its read job', async () => {
    createPhotosMock.mockResolvedValue(photoText(1));
    readJob({ hang: true });
    render(<Reader />, { wrapper: QueryWrapper });
    fireEvent.click(await pickPhotos(1));
    await waitFor(() => expect(useRouter.getState().path).toBe('/reader/read'));
    await waitFor(() => expect(readPagesMock).toHaveBeenCalledTimes(1));
    const signal = readPagesMock.mock.calls[0]![2] as AbortSignal;
    await screen.findByText(/^reading 1\/1/i);
    expect(signal.aborted).toBe(false);

    useRouter.getState().navigate('/reader');
    await waitFor(() => expect(signal.aborted).toBe(true));
    await waitFor(() => expect(useReadJob.getState().running).toBe(false));
  });
});
