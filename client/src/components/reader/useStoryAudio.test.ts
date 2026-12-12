// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { renderHook, act, cleanup } from '@testing-library/react';
import { CONFIRM_ABOVE_CALLS, type Settings } from 'shared';

const serverSpeak = vi.fn(() => Promise.resolve(new Blob()));
vi.mock('@/lib/api/tts', () => ({ ttsApi: { speak: serverSpeak } }));
const deviceSpeak = vi.fn(() => Promise.resolve('ended' as const));
vi.mock('@/lib/tts', () => ({ speak: deviceSpeak, stopSpeaking: vi.fn() }));

const { useStoryAudio } = await import('./useStoryAudio');

const paragraphs = Array.from({ length: CONFIRM_ABOVE_CALLS + 2 }, (_, i) => `Paragraph ${i}.`);
const free = { ttsEnabled: false, _ttsEffective: {} } as Pick<
  Settings,
  'ttsEnabled' | '_ttsEffective'
>;
const paid = {
  ttsEnabled: true,
  _ttsEffective: { bn: { provider: 'openrouter', pricePerChar: 0.00001 } },
} as unknown as Pick<Settings, 'ttsEnabled' | '_ttsEffective'>;

describe('Play all', () => {
  let confirm: ReturnType<typeof vi.fn>;
  beforeEach(() => {
    serverSpeak.mockClear();
    deviceSpeak.mockClear();
    confirm = vi.fn(() => false);
    window.confirm = confirm as unknown as typeof window.confirm;
  });
  afterEach(cleanup);

  it('with no server voice speaks every paragraph on the device, never the paid route, without asking', async () => {
    const { result } = renderHook(() =>
      useStoryAudio({ paragraphs, language: 'bn', settings: free })
    );
    await act(() => result.current.playAll());
    expect(serverSpeak).not.toHaveBeenCalled();
    expect(confirm).not.toHaveBeenCalled();
    expect(deviceSpeak).toHaveBeenCalledTimes(paragraphs.length);
    expect(result.current.estimate).toBeNull();
  });

  it('with the server voice asks before a long story, and a refusal makes no call', async () => {
    const { result } = renderHook(() =>
      useStoryAudio({ paragraphs, language: 'bn', settings: paid })
    );
    await act(() => result.current.playAll());
    expect(confirm).toHaveBeenCalledTimes(1);
    expect(serverSpeak).not.toHaveBeenCalled();
    expect(deviceSpeak).not.toHaveBeenCalled();
  });
});
