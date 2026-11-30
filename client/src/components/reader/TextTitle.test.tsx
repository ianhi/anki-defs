// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, cleanup, screen, fireEvent, waitFor } from '@testing-library/react';

const suggestTitle = vi.fn();
const update = vi.fn();
vi.mock('@/lib/api/texts', () => ({
  TEXTS_QUERY_KEY: ['reader', 'texts'],
  textQueryKey: (id: string) => ['reader', 'text', id],
  textsApi: {
    suggestTitle: (...a: unknown[]) => suggestTitle(...a),
    update: (...a: unknown[]) => update(...a),
  },
}));

import { TextTitle } from './TextTitle';
import { QueryWrapper } from './testUtils';
import { makeText } from './testText';

afterEach(() => {
  cleanup();
  suggestTitle.mockReset();
  update.mockReset();
});

describe('TextTitle', () => {
  it('suggests only on a tap, once, and saves only on Save', async () => {
    suggestTitle.mockResolvedValue('বাজারের দিন');
    update.mockResolvedValue({ ...makeText(), title: 'বাজারের দিন' });
    render(<TextTitle text={makeText()} />, { wrapper: QueryWrapper });
    fireEvent.click(screen.getByRole('button', { name: /rename/i }));
    expect(suggestTitle).not.toHaveBeenCalled();

    const suggest = screen.getByRole('button', { name: /suggest \(1 ai call\)/i });
    fireEvent.click(suggest);
    fireEvent.click(suggest);
    await waitFor(() =>
      expect((screen.getByLabelText('Title') as HTMLInputElement).value).toBe('বাজারের দিন')
    );
    expect(suggestTitle).toHaveBeenCalledTimes(1);
    expect(update).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(update).toHaveBeenCalledWith('t1', { title: 'বাজারের দিন' }));
  });
});
