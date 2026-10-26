// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, cleanup, screen, fireEvent } from '@testing-library/react';

vi.mock('@/hooks/useSessionCards', () => ({
  useSessionCards: () => ({ cards: [], pendingQueue: [], getWordsByLemma: () => new Set() }),
}));

import { tokenizePassage } from '@/lib/tokenize';
import { SentenceView } from './SentenceView';
import { TranslationModeToggle } from './ReaderControls';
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

const visibleSide = (container: HTMLElement) =>
  container.querySelector('[data-row="0"]:not(.hidden)')?.getAttribute('data-side');

const swipe = (el: Element, from: [number, number], to: [number, number]) => {
  fireEvent.touchStart(el, { touches: [{ clientX: from[0], clientY: from[1] }] });
  fireEvent.touchEnd(el, { changedTouches: [{ clientX: to[0], clientY: to[1] }] });
};

afterEach(cleanup);

describe('Hold translation mode', () => {
  it('keeps the English in place but concealed until pressed and held', () => {
    renderView('hidden');
    const first = screen.getAllByRole('button', { name: 'Hold to show the English' })[0]!;
    expect(first).toHaveProperty('textContent', 'Ek biral.');
    expect(first.className).toContain('text-transparent');

    fireEvent.pointerDown(first);
    expect(first.className).not.toContain('text-transparent');
    fireEvent.pointerUp(first);
    expect(first.className).toContain('text-transparent');

    fireEvent.keyDown(first, { key: ' ' });
    expect(first.className).not.toContain('text-transparent');
    fireEvent.keyUp(first, { key: ' ' });
    expect(first.className).toContain('text-transparent');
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
    const root = container.firstElementChild!;
    expect(visibleSide(container)).toBe('source');
    swipe(root, [300, 100], [150, 110]);
    expect(visibleSide(container)).toBe('translation');
    swipe(root, [100, 100], [250, 90]);
    expect(visibleSide(container)).toBe('source');
  });

  it('ignores a mostly vertical gesture and a short one', () => {
    const { container } = renderView('parallel');
    const root = container.firstElementChild!;
    swipe(root, [300, 100], [200, 300]);
    swipe(root, [300, 100], [260, 100]);
    expect(visibleSide(container)).toBe('source');
  });
});
