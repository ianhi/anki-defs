// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, cleanup, screen, fireEvent, act } from '@testing-library/react';

vi.mock('@/hooks/useSessionCards', () => ({
  useSessionCards: () => ({ cards: [], pendingQueue: [], getWordsByLemma: () => new Set() }),
}));

import { tokenizePassage } from '@/lib/tokenize';
import { SentenceView } from './SentenceView';

const passage = 'One cat. Two dogs.';
const translations = ['Ek biral.', 'Dui kukur.'];

const pager = (container: HTMLElement) => container.querySelector('[data-side-shown]')!;
const visibleSide = (container: HTMLElement) => pager(container).getAttribute('data-side-shown');

const swipe = (el: Element, from: [number, number], to: [number, number]) => {
  const point = (p: [number, number]) => [{ clientX: p[0], clientY: p[1] }];
  fireEvent.touchStart(el, { touches: point(from) });
  fireEvent.touchMove(el, { touches: point(to) });
  fireEvent.touchEnd(el, { changedTouches: point(to) });
};

afterEach(cleanup);

// Gestures on the passage must never start a paid lookup by accident: only a plain tap on a
// word does (CLAUDE.md Cost Safety). Layout and animation are checked on a real phone.
describe('Reader gestures vs paid word lookups', () => {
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
          marks={new Map()}
        />
      );
      const lines = screen.getAllByRole('button', { name: 'Hold to show the English' });
      expect(lines.map((l) => l.textContent)).toEqual(translations);
      const concealed = () => lines.map((l) => l.className.includes('text-transparent'));
      expect(concealed()).toEqual([true, true]);

      // Hold on a word: everything shows, and the release is not a word tap.
      const word = screen.getByText('cat');
      fireEvent.pointerDown(word, { clientX: 10, clientY: 10 });
      act(() => vi.advanceTimersByTime(450));
      expect(concealed()).toEqual([false, false]);
      fireEvent.pointerUp(word);
      fireEvent.click(word);
      expect(concealed()).toEqual([true, true]);
      expect(onTokenTap).not.toHaveBeenCalled();

      // A quick tap is still a word tap and shows nothing.
      fireEvent.pointerDown(word, { clientX: 10, clientY: 10 });
      fireEvent.pointerUp(word);
      fireEvent.click(word);
      act(() => vi.advanceTimersByTime(450));
      expect(concealed()).toEqual([true, true]);
      expect(onTokenTap).toHaveBeenCalledTimes(1);

      // Moving (a scroll) before the delay cancels the hold.
      fireEvent.pointerDown(word, { clientX: 10, clientY: 10 });
      fireEvent.pointerMove(word, { clientX: 10, clientY: 40 });
      act(() => vi.advanceTimersByTime(450));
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

  it('the release of a swipe is not a word tap, but the next real tap is', async () => {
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
        marks={new Map()}
      />
    );
    const token = screen.getByText('cat');
    swipe(token, [300, 100], [150, 100]);
    fireEvent.click(token);
    expect(onTokenTap).not.toHaveBeenCalled();
    // Browsers often send no click after a drag; the guard must not eat the next tap.
    await new Promise((r) => setTimeout(r, 400));
    fireEvent.click(token);
    expect(onTokenTap).toHaveBeenCalledTimes(1);
    // A swipe with no click at all must not eat the next tap either.
    swipe(token, [150, 100], [300, 100]);
    await new Promise((r) => setTimeout(r, 400));
    fireEvent.click(token);
    expect(onTokenTap).toHaveBeenCalledTimes(2);
    expect(visibleSide(container)).toBe('source');
  });
});
