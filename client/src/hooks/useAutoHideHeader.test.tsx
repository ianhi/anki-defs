// @vitest-environment jsdom
import { describe, it, expect, afterEach, beforeEach } from 'vitest';
import { render, cleanup, fireEvent, screen } from '@testing-library/react';
import { useRef } from 'react';
import { useAutoHideHeader } from './useAutoHideHeader';

function Harness({ screenKey }: { screenKey: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const hidden = useAutoHideHeader(ref, screenKey);
  return (
    <div ref={ref}>
      <span data-testid="state">{hidden ? 'hidden' : 'shown'}</span>
      <div data-testid="content" />
      <aside>
        <div data-testid="panel" />
      </aside>
    </div>
  );
}

const scrollTo = (el: HTMLElement, top: number, timeStamp: number) => {
  Object.defineProperty(el, 'scrollTop', { value: top, configurable: true });
  const e = new Event('scroll');
  Object.defineProperty(e, 'timeStamp', { value: timeStamp });
  fireEvent(el, e);
};
const state = () => screen.getByTestId('state').textContent;

beforeEach(() => {
  window.matchMedia = ((q: string) => ({ matches: q.includes('max-width') })) as never;
});
afterEach(cleanup);

describe('useAutoHideHeader (phones)', () => {
  it('hides on scroll down, shows on a quick upward swipe or at the top', () => {
    render(<Harness screenKey="a" />);
    const content = screen.getByTestId('content');
    scrollTo(content, 100, 0);
    scrollTo(content, 200, 100);
    expect(state()).toBe('hidden');
    scrollTo(content, 190, 200); // slow upward drift: stays hidden
    expect(state()).toBe('hidden');
    scrollTo(content, 100, 216); // quick swipe up
    expect(state()).toBe('shown');
    scrollTo(content, 300, 300);
    expect(state()).toBe('hidden');
    scrollTo(content, 0, 2000);
    expect(state()).toBe('shown');
  });

  it('ignores scrolling inside panels and shows again on a new screen', () => {
    const { rerender } = render(<Harness screenKey="a" />);
    const panel = screen.getByTestId('panel');
    scrollTo(panel, 100, 0);
    scrollTo(panel, 300, 100);
    expect(state()).toBe('shown');
    const content = screen.getByTestId('content');
    scrollTo(content, 100, 0);
    scrollTo(content, 300, 100);
    expect(state()).toBe('hidden');
    rerender(<Harness screenKey="b" />);
    expect(state()).toBe('shown');
  });
});
