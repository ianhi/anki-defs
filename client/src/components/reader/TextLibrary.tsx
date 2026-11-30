import { useState } from 'react';
import { Library, Loader2, Trash2 } from 'lucide-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import type { TextSummary } from 'shared';
import { TEXTS_QUERY_KEY, textsApi } from '@/lib/api/texts';
import { Button } from '../ui/Button';
import { plural } from '@/lib/utils';
import { useReaderStore } from './readerStore';
import { showText } from './openText';

const KIND_LABELS = { notes: 'Text', pdf: 'PDF', story: 'Story' } as const;

/** A few words of detail under a row's title: "Story · A2", "PDF · 3/12 pages",
 *  "Text · 4 pages · 1 recording". */
function textDetail(t: TextSummary): string {
  const parts: string[] = [KIND_LABELS[t.kind]];
  if (t.kind === 'story' && t.level) parts.push(t.level);
  if (t.kind === 'pdf' || t.readPages < t.pageCount) {
    parts.push(`${t.readPages}/${t.pageCount} pages`);
  } else if (t.pageCount > 1) {
    parts.push(plural(t.pageCount, 'page'));
  }
  if (t.recordingCount > 0) parts.push(plural(t.recordingCount, 'recording'));
  return parts.join(' · ');
}

/**
 * Every saved Text, most recently updated first. The list is a free local GET (fetched once
 * on mount, no polling); open and delete are explicit taps. It fills the height its parent
 * gives it and scrolls inside, so the list arriving later does not move the page.
 */
export function TextLibrary() {
  const queryClient = useQueryClient();
  const { data, isLoading, error } = useQuery({
    queryKey: TEXTS_QUERY_KEY,
    queryFn: textsApi.list,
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
      showText(queryClient, await textsApi.get(id));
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
      await textsApi.delete(id);
      if (useReaderStore.getState().textId === id) {
        useReaderStore.setState({ textId: null, pageId: null });
      }
      await queryClient.invalidateQueries({ queryKey: TEXTS_QUERY_KEY });
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyId(null);
    }
  };

  const message =
    actionError ??
    (error instanceof Error ? error.message : null) ??
    (isLoading ? 'Loading…' : data && data.length === 0 ? 'Nothing saved yet' : null);

  return (
    <section
      className="flex min-h-0 flex-1 flex-col gap-1 sm:rounded-md sm:border sm:border-border sm:bg-card sm:p-3"
      aria-label="Library"
    >
      <div className="flex items-center gap-2 px-1 text-sm font-medium sm:px-0">
        <Library className="h-4 w-4 text-muted-foreground" />
        Library
      </div>
      <div data-keep-header className="min-h-0 flex-1 overflow-y-auto">
        {message && <p className="px-1 py-2 text-xs text-muted-foreground sm:px-0">{message}</p>}
        <ul className="divide-y divide-border">
          {(data ?? []).map((s) => (
            <li key={s.id} className="flex items-center gap-2 px-1 py-2.5 sm:px-0">
              <button
                type="button"
                disabled={busyId !== null}
                onClick={() => void open(s.id)}
                className="min-w-0 flex-1 text-left disabled:opacity-60"
              >
                <span className="block truncate text-base sm:text-sm">{s.title}</span>
                <span className="block truncate text-xs text-muted-foreground">
                  {textDetail(s)} · {new Date(s.updatedAt).toLocaleDateString()}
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
                  title="Delete"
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
