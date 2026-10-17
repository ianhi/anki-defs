import type { Story, StoryRequest, StoryStreamEvent, StorySummary } from 'shared';
import { fetchJson, streamSSE } from './core';

export const STORIES_QUERY_KEY = ['reader', 'stories'] as const;

export const storyApi = {
  /** One paid AI call. Call only from an explicit click; never retried. */
  stream: (body: StoryRequest, signal?: AbortSignal) =>
    streamSSE<StoryStreamEvent>('/reader/story', body, signal),
  /** Free local reads of the saved library. */
  list: () => fetchJson<StorySummary[]>('/reader/stories'),
  get: (id: string) => fetchJson<Story>(`/reader/stories/${encodeURIComponent(id)}`),
  delete: (id: string) =>
    fetchJson<unknown>(`/reader/stories/${encodeURIComponent(id)}`, { method: 'DELETE' }),
};
