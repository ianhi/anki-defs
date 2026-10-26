import { useState } from 'react';
import { useRouter } from '@/lib/router';
import { Library, Loader2, Trash2 } from 'lucide-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { STORIES_QUERY_KEY, storyApi } from '@/lib/api/story';
import { Button } from '../ui/Button';
import { useReaderStore } from './readerStore';

/**
 * Saved stories, newest first. The list is a free local GET (fetched once on mount, no
 * polling); open and delete are explicit taps. The scroll box has a fixed height so the
 * list arriving later does not move the page.
 */
export function StoryLibrary() {
  const queryClient = useQueryClient();
  const loadStory = useReaderStore((s) => s.loadStory);
  const { data, isLoading, error } = useQuery({
    queryKey: STORIES_QUERY_KEY,
    queryFn: storyApi.list,
    refetchOnWindowFocus: false,
    retry: false,
  });
  const [busyId, setBusyId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const open = async (id: string) => {
    if (busyId) return;
    setBusyId(id);
    setActionError(null);
    try {
      loadStory(await storyApi.get(id));
      useRouter.getState().navigate('/reader/read');
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyId(null);
    }
  };

  const remove = async (id: string, title: string) => {
    if (busyId) return;
    if (!window.confirm(`Delete "${title}" from your library?`)) return;
    setBusyId(id);
    setActionError(null);
    try {
      await storyApi.delete(id);
      await queryClient.invalidateQueries({ queryKey: STORIES_QUERY_KEY });
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyId(null);
    }
  };

  const message =
    actionError ??
    (error instanceof Error ? error.message : null) ??
    (isLoading ? 'Loading…' : data && data.length === 0 ? 'No stories yet.' : null);

  return (
    <section className="space-y-2 rounded-md border border-border bg-card p-3" aria-label="Library">
      <div className="flex items-center gap-2 text-sm font-medium">
        <Library className="h-4 w-4 text-muted-foreground" />
        Library
      </div>
      <div className="h-40 overflow-y-auto">
        {message && <p className="text-xs text-muted-foreground">{message}</p>}
        <ul className="divide-y divide-border">
          {(data ?? []).map((s) => (
            <li key={s.id} className="flex items-center gap-2 py-1.5">
              <button
                type="button"
                disabled={busyId !== null}
                onClick={() => void open(s.id)}
                className="min-w-0 flex-1 text-left disabled:opacity-60"
              >
                <span className="block truncate text-sm">{s.title}</span>
                <span className="block truncate text-xs text-muted-foreground">
                  {s.deck} · {s.level} · {s.lengthWords} words ·{' '}
                  {new Date(s.createdAt).toLocaleDateString()}
                </span>
              </button>
              {busyId === s.id ? (
                <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
              ) : (
                <Button
                  variant="ghost"
                  size="icon"
                  className="h-8 w-8"
                  disabled={busyId !== null}
                  title="Delete story"
                  aria-label={`Delete ${s.title}`}
                  onClick={() => void remove(s.id, s.title)}
                >
                  <Trash2 className="h-4 w-4" />
                </Button>
              )}
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
