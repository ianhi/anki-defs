import { useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Loader2, Pencil } from 'lucide-react';
import type { Text } from 'shared';
import { textsApi } from '@/lib/api/texts';
import { notifyUsageChanged } from '@/lib/api/core';
import { errorMessage } from '@/lib/utils';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { textCache } from './openText';

/**
 * The open Text's title; tap it to rename. "Suggest (1 AI call)" asks the cheap model and puts
 * its title in the box (nothing is saved until Save, which is free). Never retried.
 */
export function TextTitle({ text }: { text: Text }) {
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState<string | null>(null);
  const [busy, setBusy] = useState<'suggest' | 'save' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const busyRef = useRef(false);

  const act = async (kind: 'suggest' | 'save', job: () => Promise<void>) => {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(kind);
    setError(null);
    try {
      await job();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      busyRef.current = false;
      setBusy(null);
    }
  };

  const suggest = () =>
    act('suggest', async () => {
      try {
        setDraft(await textsApi.suggestTitle(text.id));
      } finally {
        notifyUsageChanged();
      }
    });
  const save = () =>
    act('save', async () => {
      const title = draft?.trim();
      if (!title) return;
      if (title !== text.title)
        textCache.head(queryClient, await textsApi.update(text.id, { title }));
      setDraft(null);
    });

  if (draft === null) {
    return (
      <button
        type="button"
        className="group flex min-w-0 items-center gap-2 text-left"
        onClick={() => setDraft(text.title)}
        aria-label={`Rename “${text.title}”`}
      >
        <h2 className="truncate text-lg font-semibold">{text.title}</h2>
        <Pencil className="h-4 w-4 shrink-0 text-muted-foreground opacity-60 group-hover:opacity-100" />
      </button>
    );
  }

  return (
    <div className="space-y-1">
      <div className="flex flex-wrap items-center gap-2">
        <Input
          autoFocus
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') void save();
            if (e.key === 'Escape') setDraft(null);
          }}
          className="min-w-0 flex-1"
          aria-label="Title"
        />
        <Button size="sm" variant="outline" disabled={busy !== null} onClick={() => void suggest()}>
          {busy === 'suggest' && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
          Suggest (1 AI call)
        </Button>
        <Button size="sm" disabled={busy !== null || !draft.trim()} onClick={() => void save()}>
          Save
        </Button>
        <Button size="sm" variant="ghost" disabled={busy !== null} onClick={() => setDraft(null)}>
          Cancel
        </Button>
      </div>
      <p className="min-h-4 text-xs text-destructive" role={error ? 'alert' : undefined}>
        {error ?? ''}
      </p>
    </div>
  );
}
