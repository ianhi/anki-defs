import { useCallback, useRef, useState } from 'react';
import { useRouter } from '@/lib/router';
import type { StoryRequest, StoryStreamEvent } from 'shared';
import { assertNever } from 'shared';
import { useQueryClient } from '@tanstack/react-query';
import { STORIES_QUERY_KEY, storyApi } from '@/lib/api/story';
import { notifyUsageChanged } from '@/lib/api/core';
import { useStreamingFetch } from '@/hooks/useStreamingFetch';
import { createLogger } from '@/lib/logger';
import { useReaderStore } from './readerStore';

const log = createLogger('Reader');

/**
 * Story generation: ONE paid AI call per `generate()`, and `generate` is only ever called
 * from a button handler (Write me a story / Try again). There is no effect here, no
 * retry after an error or abort, and a re-entry guard so a double tap cannot start a
 * second request. `useStreamingFetch` aborts the stream on unmount. Breaker trips reach
 * the banner through the API layer's listener; this hook only shows the message.
 */
export function useStoryGenerator() {
  const queryClient = useQueryClient();
  const loadStory = useReaderStore((s) => s.loadStory);
  const { run, isRunning } = useStreamingFetch<StoryStreamEvent>();
  const busy = useRef(false);
  const [error, setError] = useState<string | null>(null);
  const [lastRequest, setLastRequest] = useState<StoryRequest | null>(null);

  const generate = useCallback(
    (request: StoryRequest) => {
      if (busy.current) return;
      busy.current = true;
      setError(null);
      setLastRequest(request);
      let received = false;
      run((signal) => storyApi.stream(request, signal), {
        onEvent: (event) => {
          switch (event.type) {
            case 'story':
              received = true;
              loadStory(event.data);
              // Open it, unless the user has moved on to another screen meanwhile.
              if (useRouter.getState().path === '/reader/story') {
                useRouter.getState().navigate('/reader/read');
              }
              void queryClient.invalidateQueries({ queryKey: STORIES_QUERY_KEY });
              break;
            case 'usage':
            case 'done':
              break;
            case 'circuit_open':
              setError(event.data.message);
              break;
            case 'error':
              setError(event.data);
              break;
            default:
              assertNever(event);
          }
        },
        onError: (msg) => {
          log.error('Story generation failed', msg);
          setError(msg);
        },
        onSettled: () => {
          busy.current = false;
          notifyUsageChanged();
          if (!received) setError((prev) => prev ?? 'No story was returned.');
        },
      });
    },
    [run, loadStory, queryClient]
  );

  return { generate, isGenerating: isRunning, error, lastRequest };
}

export type StoryGenerator = ReturnType<typeof useStoryGenerator>;
