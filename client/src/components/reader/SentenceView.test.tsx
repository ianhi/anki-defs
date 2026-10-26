// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, cleanup, screen, fireEvent, act } from '@testing-library/react';

vi.mock('@/hooks/useSessionCards', () => ({
  useSessionCards: () => ({ cards: [], pendingQueue: [], getWordsByLemma: () => new Set() }),
}));

import { tokenizePassage } from '@/lib/tokenize';
import { SentenceView } from './SentenceView';
import { TranslationModeToggle } from './ReaderControls';
import { useReaderStore } from './readerStore';
import type { TranslationMode } from './readerStore';

const passage = 'One cat. Two dogs.';
const translations = ['Ek biral.', 'Dui kukur.'];

function renderView(translationMode: TranslationMode) {
  return render(
    <SentenceView
      passage={passage}
      tokenized={tokenizePassage(passage, 'en')}
      activeTokenStart={null}
      onTokenTap={() => {}}
      translationMode={translationMode}
      translations={translations}
      isTranslating={false}
      unknownSurfaceSet={null}
    />
  );
}

const pager = (container: HTMLElement) => container.querySelector('[data-side-shown]')!;
const visibleSide = (container: HTMLElement) => pager(container).getAttribute('data-side-shown');

const swipe = (el: Element, from: [number, number], to: [number, number]) => {
  const point = (p: [number, number]) => [{ clientX: p[0], clientY: p[1] }];
  fireEvent.touchStart(el, { touches: point(from) });
  fireEvent.touchMove(el, { touches: point(to) });
  fireEvent.touchEnd(el, { changedTouches: point(to) });
};

afterEach(cleanup);

describe('Hold translation mode', () => {
  it('holding anywhere reveals every English line; release hides them', () => {
    vi.useFakeTimers();
    try {
      const onTokenTap = vi.fn();
      render(
        <SentenceView
          passage={passage}
          tokenized={tokenizePassage(passage, 'en')}
          activeTokenStart={null}
          onTokenTap={onTokenTap}
          translationMode="hidden"
          translations={translations}
          isTranslating={false}
          unknownSurfaceSet={null}
        />
      );
      const lines = screen.getAllByRole('button', { name: 'Hold to show the English' });
      expect(lines.map((l) => l.textContent)).toEqual(translations);
      const concealed = () => lines.map((l) => l.className.includes('text-transparent'));
      expect(concealed()).toEqual([true, true]);

      // Hold on a word: everything shows, and the release is not a word tap.
      const word = screen.getByText('cat');
      fireEvent.pointerDown(word, { clientX: 10, clientY: 10 });
      act(() => vi.advanceTimersByTime(250));
      expect(concealed()).toEqual([false, false]);
      fireEvent.pointerUp(word);
      fireEvent.click(word);
      expect(concealed()).toEqual([true, true]);
      expect(onTokenTap).not.toHaveBeenCalled();

      // A quick tap is still a word tap and shows nothing.
      fireEvent.pointerDown(word, { clientX: 10, clientY: 10 });
      fireEvent.pointerUp(word);
      fireEvent.click(word);
      act(() => vi.advanceTimersByTime(250));
      expect(concealed()).toEqual([true, true]);
      expect(onTokenTap).toHaveBeenCalledTimes(1);

      // Moving (a scroll) before the delay cancels the hold.
      fireEvent.pointerDown(word, { clientX: 10, clientY: 10 });
      fireEvent.pointerMove(word, { clientX: 10, clientY: 40 });
      act(() => vi.advanceTimersByTime(250));
      expect(concealed()).toEqual([true, true]);

      // Keyboard: Space held on a line.
      fireEvent.keyDown(lines[0]!, { key: ' ' });
      expect(concealed()).toEqual([false, false]);
      fireEvent.keyUp(lines[0]!, { key: ' ' });
      expect(concealed()).toEqual([true, true]);
    } finally {
      vi.useRealTimers();
    }
  });

  it('is selectable from the English toggle', () => {
    const onChange = vi.fn();
    render(<TranslationModeToggle mode="inline" isLoading={false} onChange={onChange} />);
    fireEvent.click(screen.getByRole('button', { name: /hidden until you press and hold/ }));
    expect(onChange).toHaveBeenCalledWith('hidden');
  });
});

describe('Parallel mode swipe (phone)', () => {
  it('a left swipe shows the English, a right swipe the target', () => {
    const { container } = renderView('parallel');
    const root = pager(container);
    expect(visibleSide(container)).toBe('source');
    swipe(root, [300, 100], [150, 110]);
    expect(visibleSide(container)).toBe('translation');
    swipe(root, [100, 100], [250, 90]);
    expect(visibleSide(container)).toBe('source');
  });

  it('ignores a mostly vertical gesture and a short one', () => {
    const { container } = renderView('parallel');
    const root = pager(container);
    swipe(root, [300, 100], [200, 300]);
    swipe(root, [300, 100], [280, 100]);
    expect(visibleSide(container)).toBe('source');
  });

  it('puts each sentence and its English in one grid row, so both sides keep their height', () => {
    const { container } = renderView('parallel');
    const cells = [...container.querySelectorAll('[data-row]')].map(
      (c) => `${c.getAttribute('data-row')}:${c.getAttribute('data-side')}`
    );
    expect(cells).toEqual(['0:source', '0:translation', '1:source', '1:translation']);
  });

  it('a tap after a swipe does not count as a word tap', () => {
    const onTokenTap = vi.fn();
    const { container } = render(
      <SentenceView
        passage={passage}
        tokenized={tokenizePassage(passage, 'en')}
        activeTokenStart={null}
        onTokenTap={onTokenTap}
        translationMode="parallel"
        translations={translations}
        isTranslating={false}
        unknownSurfaceSet={null}
      />
    );
    const token = screen.getByText('cat');
    swipe(token, [300, 100], [150, 100]);
    fireEvent.click(token);
    expect(onTokenTap).not.toHaveBeenCalled();
    fireEvent.click(token);
    expect(onTokenTap).toHaveBeenCalledTimes(1);
    expect(visibleSide(container)).toBe('translation');
  });
});

describe('Pinch to resize the reading text', () => {
  const touches = (d: number) => [
    { clientX: 100, clientY: 100 },
    { clientX: 100 + d, clientY: 100 },
  ];

  it('two fingers spreading enlarge the text and the size is remembered; one finger is not a pinch', () => {
    useReaderStore.getState().setTextScale(1);
    const { container } = renderView('inline');
    const root = container.firstElementChild as HTMLElement;
    fireEvent.touchStart(root, { touches: touches(100) });
    fireEvent.touchMove(root, { touches: touches(150) });
    expect(root.style.fontSize).toBe('1.5rem');
    fireEvent.touchEnd(root, { touches: [] });
    expect(useReaderStore.getState().textScale).toBe(1.5);

    fireEvent.touchStart(root, { touches: touches(100).slice(0, 1) });
    fireEvent.touchMove(root, { touches: [{ clientX: 300, clientY: 100 }] });
    fireEvent.touchEnd(root, { touches: [] });
    expect(useReaderStore.getState().textScale).toBe(1.5);
    useReaderStore.getState().setTextScale(1);
  });
});
