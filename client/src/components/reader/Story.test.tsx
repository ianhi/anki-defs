// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, cleanup, screen, fireEvent, waitFor } from '@testing-library/react';
import type { Story, StoryStreamEvent } from 'shared';

const streamMock = vi.fn();
vi.mock('@/lib/api/story', () => ({
  STORIES_QUERY_KEY: ['reader', 'stories'],
  storyApi: {
    stream: (...a: unknown[]) => streamMock(...a),
    list: () => Promise.resolve([]),
    get: vi.fn(),
    delete: vi.fn(),
  },
}));
const speakMock = vi.fn();
vi.mock('@/lib/api/tts', () => ({ ttsApi: { speak: (...a: unknown[]) => speakMock(...a) } }));
vi.mock('@/hooks/useSettings', () => ({
  useSettingsStore: (sel: (s: unknown) => unknown) =>
    sel({
      settings: {
        defaultDeck: 'D',
        storyTargetKnownPct: 90,
        ttsEnabled: true,
        _ttsEffective: { 'bn-IN': { provider: 'openrouter' } },
      },
    }),
}));
vi.mock('@/hooks/useAnki', () => ({ useDecks: () => ({ data: ['D', 'E'] }) }));

import { useReaderStore } from './readerStore';
import { StoryPanel } from './StoryPanel';
import { StoryReading } from './StoryReading';
import { useStoryGenerator } from './useStoryGenerator';
import { QueryWrapper } from './testUtils';

const makeStory = (n: number): Story => ({
  id: 's1',
  deck: 'D',
  title: 'The market',
  titleTranslation: 'The market (en)',
  paragraphs: Array.from({ length: n }, (_, i) => `Paragraph ${i + 1}.`),
  newWords: [{ word: 'haat', gloss: 'market' }],
  lengthWords: 300,
  targetKnownPct: 95,
  level: 'A2',
  createdAt: 1,
});

/** A stream that yields the story only once `release()` is called. */
function gatedStream(story: Story) {
  let release: () => void = () => {};
  const gate = new Promise<void>((r) => (release = r));
  async function* gen(): AsyncGenerator<StoryStreamEvent> {
    await gate;
    yield { type: 'story', data: story };
    yield { type: 'done', data: null };
  }
  return { gen, release };
}

function Harness() {
  const generator = useStoryGenerator();
  const story = useReaderStore((s) => s.currentStory);
  return (
    <>
      <StoryPanel generator={generator} />
      {story && (
        <StoryReading
          story={story}
          language="bn-IN"
          generator={generator}
          result={null}
          knownShare={null}
          isChecking={false}
        />
      )}
    </>
  );
}

beforeEach(() => {
  useReaderStore.getState().reset();
  // Audio that "plays" instantly and ends.
  vi.stubGlobal(
    'Audio',
    class {
      private l = new Map<string, () => void>();
      ended = false;
      addEventListener(t: string, f: () => void) {
        this.l.set(t, f);
      }
      pause() {}
      play() {
        this.ended = true;
        void Promise.resolve().then(() => this.l.get('ended')?.());
        return Promise.resolve();
      }
    }
  );
  URL.createObjectURL = () => 'blob:x';
  URL.revokeObjectURL = () => {};
  speakMock.mockResolvedValue(new Blob(['x']));
});

afterEach(() => {
  cleanup();
  streamMock.mockReset();
  speakMock.mockReset();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('story generation', () => {
  it('sends exactly one request with the chosen params, disabled while pending, then loads the story', async () => {
    const { gen, release } = gatedStream(makeStory(2));
    streamMock.mockImplementation(() => gen());
    render(<Harness />, { wrapper: QueryWrapper });

    fireEvent.click(screen.getByRole('button', { name: '300' }));
    fireEvent.click(screen.getByRole('button', { name: 'B2' }));
    expect(screen.getByText('Natural prose, varied grammar')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: '95%' }));
    fireEvent.change(screen.getByLabelText(/topic/i), { target: { value: 'market' } });
    fireEvent.change(screen.getByLabelText(/must-use/i), { target: { value: 'a, b' } });
    const button = screen.getByRole('button', { name: /write me a story/i });
    fireEvent.click(button);
    fireEvent.click(button);

    await waitFor(() => expect((button as HTMLButtonElement).disabled).toBe(true));
    expect(streamMock).toHaveBeenCalledTimes(1);
    expect(streamMock.mock.calls[0]![0]).toEqual({
      deck: 'D',
      lengthWords: 300,
      targetKnownPct: 95,
      level: 'B2',
      topic: 'market',
      targetWords: ['a', 'b'],
    });

    release();
    await screen.findByText('The market');
    const state = useReaderStore.getState();
    expect(state.passage).toBe('Paragraph 1.\n\nParagraph 2.');
    expect(state.isReading).toBe(true);
    expect(state.showComprehensibility).toBe(true);
    expect(state.currentStory?.id).toBe('s1');
    expect(streamMock).toHaveBeenCalledTimes(1);
  });

  it('Try again sends one more request with the same inputs, and nothing automatic', async () => {
    streamMock.mockImplementation(() => {
      const { gen, release } = gatedStream(makeStory(2));
      release();
      return gen();
    });
    render(<Harness />, { wrapper: QueryWrapper });
    fireEvent.click(screen.getByRole('button', { name: '300' }));
    fireEvent.click(screen.getByRole('button', { name: /write me a story/i }));
    fireEvent.click(await screen.findByRole('button', { name: /try again/i }));
    await waitFor(() => expect(streamMock).toHaveBeenCalledTimes(2));
    await new Promise((r) => setTimeout(r, 20));
    expect(streamMock).toHaveBeenCalledTimes(2);
    expect(streamMock.mock.calls[1]![0]).toEqual(streamMock.mock.calls[0]![0]);
    expect(streamMock.mock.calls[1]![0].lengthWords).toBe(300);
  });
});

describe('story new words', () => {
  function Reading({ withResult }: { withResult: boolean }) {
    const generator = useStoryGenerator();
    return (
      <StoryReading
        story={makeStory(1)}
        language="bn-IN"
        generator={generator}
        result={
          withResult
            ? {
                passage: 'p',
                deck: 'D',
                total: 10,
                knownCount: 9,
                unknownSurfaces: ['bazaare'],
                newWords: [{ word: 'bazaar', gloss: 'bazaar (shop)' }],
              }
            : null
        }
        knownShare={withResult ? { pct: 90, knownTokens: 9, totalTokens: 10 } : null}
        isChecking={false}
      />
    );
  }

  it('the count and the chips both come from the check result, not the model list', () => {
    render(<Reading withResult />, { wrapper: QueryWrapper });

    expect(screen.getByText(/90% of words known · 1 new words/)).toBeTruthy();
    expect(screen.getByText('bazaar')).toBeTruthy();
    expect(screen.queryByText('haat')).toBeNull(); // the story's saved list is superseded
  });

  it('shows the code-decided list saved with the story until the check lands', () => {
    render(<Reading withResult={false} />, { wrapper: QueryWrapper });

    expect(screen.getByText('haat')).toBeTruthy();
  });
});

describe('story audio', () => {
  const seed = (n: number) => {
    useReaderStore.getState().loadStory(makeStory(n));
    render(<Harness />, { wrapper: QueryWrapper });
  };

  it('asks before playing more than CONFIRM_ABOVE_CALLS paragraphs and makes no call if declined', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    seed(7);
    fireEvent.click(screen.getByRole('button', { name: /play all/i }));
    await new Promise((r) => setTimeout(r, 20));
    expect(confirm).toHaveBeenCalledTimes(1);
    expect(speakMock).not.toHaveBeenCalled();

    confirm.mockReturnValue(true);
    fireEvent.click(screen.getByRole('button', { name: /play all/i }));
    await waitFor(() => expect(speakMock).toHaveBeenCalledTimes(7));
  });

  it('does not ask for a short story', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    seed(3);
    fireEvent.click(screen.getByRole('button', { name: /play all/i }));
    await waitFor(() => expect(speakMock).toHaveBeenCalledTimes(3));
    expect(confirm).not.toHaveBeenCalled();
  });

  it('stops at the first error', async () => {
    speakMock
      .mockResolvedValueOnce(new Blob(['x']))
      .mockRejectedValueOnce(new Error('tts down'))
      .mockResolvedValue(new Blob(['x']));
    seed(4);
    fireEvent.click(screen.getByRole('button', { name: /play all/i }));
    await screen.findByText('tts down');
    await new Promise((r) => setTimeout(r, 20));
    expect(speakMock).toHaveBeenCalledTimes(2);
  });
});
