import { useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { textsApi } from '@/lib/api/texts';
import { Button } from '../ui/Button';
import { MismatchBanner } from './ReaderControls';
import { useReaderStore } from './readerStore';
import { showText } from './openText';
import type { useComprehensibility } from './useComprehensibility';

interface PassageEditorProps {
  comprehension: ReturnType<typeof useComprehensibility>;
  mismatchMessage: string | null;
  /** The deck in use; only its language is stored with a new text. */
  deck: string;
}

/**
 * "Paste text" screen. Read saves the box as a pasted Text (free) and opens it; when the box
 * holds an open pasted or photographed text (Edit), Read updates that text in place instead.
 */
export function PassageEditor({ comprehension, mismatchMessage, deck }: PassageEditorProps) {
  const queryClient = useQueryClient();
  const draft = useReaderStore((s) => s.draft);
  const setDraft = useReaderStore((s) => s.setDraft);
  const editing = useReaderStore((s) => s.editing);
  const busyRef = useRef(false);
  const [error, setError] = useState<string | null>(null);

  const onRead = async () => {
    if (busyRef.current || !draft.trim() || !deck) return;
    busyRef.current = true;
    setError(null);
    try {
      const openId = useReaderStore.getState().textId;
      const text =
        editing && openId
          ? await textsApi.update(openId, { content: draft })
          : await textsApi.createPaste(deck, draft);
      useReaderStore.setState({ draft: '', editing: false });
      showText(queryClient, text, 0);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      busyRef.current = false;
    }
  };

  return (
    <div className="max-w-3xl mx-auto space-y-4">
      {comprehension.enabled && (
        // Reserved line: appears when the user switches the feature on, so
        // filling it later never moves the text below.
        <div className="flex min-h-7 items-center gap-2 text-xs text-muted-foreground">
          {comprehension.pendingIndexCalls !== null && (
            <>
              <span>Deck index not built ({comprehension.pendingIndexCalls} AI calls)</span>
              <Button
                variant="outline"
                size="sm"
                disabled={comprehension.isChecking}
                onClick={() => comprehension.startCheck(true)}
              >
                Build index
              </Button>
            </>
          )}
        </div>
      )}
      {mismatchMessage && <MismatchBanner message={mismatchMessage} />}
      <textarea
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        placeholder="Paste text here…"
        className="w-full min-h-[40vh] p-3 rounded-md border border-input bg-background text-base leading-relaxed resize-y focus:outline-none focus:ring-2 focus:ring-ring"
      />
      <div className="flex items-center justify-between gap-2">
        <p className="min-h-5 text-xs text-destructive" role={error ? 'alert' : undefined}>
          {error ?? ''}
        </p>
        <div className="flex items-center gap-2">
          {draft && (
            <Button variant="ghost" size="sm" onClick={() => setDraft('')} title="Clear passage">
              Clear
            </Button>
          )}
          <Button onClick={() => void onRead()} disabled={!draft.trim() || !deck} size="sm">
            Read
          </Button>
        </div>
      </div>
    </div>
  );
}
