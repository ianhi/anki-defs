import type { Story, StoryRequest, StoryStreamEvent, StorySummary } from 'shared';
import { fetchJson, streamSSE } from './core';

export const STORIES_QUERY_KEY = ['reader', 'stories'] as const;

export const storyApi = {
  /** One paid AI call. Call only from an explicit click; never retried. */
  stream: (body: StoryRequest, signal?: AbortSignal) =>
    streamSSE<StoryStreamEvent>('/reader/story', body, signal),
  /** Free local reads of the saved library. */
  list: () => fetchJson<{ stories: StorySummary[] }>('/reader/stories').then((r) => r.stories),
  get: (id: string) =>
    fetchJson<{ story: Story }>(`/reader/stories/${encodeURIComponent(id)}`).then((r) => r.story),
  delete: (id: string) =>
    fetchJson<unknown>(`/reader/stories/${encodeURIComponent(id)}`, { method: 'DELETE' }),
};
