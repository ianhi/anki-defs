import { useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { textsApi } from '@/lib/api/texts';
import { Button } from '../ui/Button';
import { MismatchBanner } from './ReaderControls';
import { useReaderStore } from './readerStore';
import { goToPage, showText, textCache } from './openText';
import { useRouter } from '@/lib/router';
import type { useComprehensibility } from './useComprehensibility';

interface PassageEditorProps {
  comprehension: ReturnType<typeof useComprehensibility>;
  mismatchMessage: string | null;
  /** The language a new text is stored with. */
  language: string;
}

/**
 * "Paste text" screen; all free. By `readerStore.target`, the button saves the box as a new
 * Text ("Read"), as a new page of the open Text ("Add page"), or as the edited page ("Save"),
 * then opens it.
 */
export function PassageEditor({ comprehension, mismatchMessage, language }: PassageEditorProps) {
  const queryClient = useQueryClient();
  const draft = useReaderStore((s) => s.draft);
  const setDraft = useReaderStore((s) => s.setDraft);
  const target = useReaderStore((s) => s.target);
  const busyRef = useRef(false);
  const [error, setError] = useState<string | null>(null);

  const onRead = async () => {
    if (busyRef.current || !draft.trim()) return;
    busyRef.current = true;
    setError(null);
    try {
      if (target.kind === 'new') {
        const text = await textsApi.createPaste(language, draft);
        useReaderStore.setState({ draft: '' });
        showText(queryClient, text);
        return;
      }
      if (target.kind === 'addPage') {
        const pages = await textsApi.addPastedPages(target.textId, [draft], target.after);
        textCache.insertPages(queryClient, target.textId, pages, target.after);
        const [page] = pages;
        if (page) goToPage(queryClient, target.textId, page.id);
      } else {
        const page = await textsApi.updatePage(target.textId, target.pageId, { content: draft });
        textCache.page(queryClient, target.textId, page);
      }
      useReaderStore.setState({ draft: '', target: { kind: 'new' } });
      useRouter.getState().navigate('/reader/read');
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
          <Button onClick={() => void onRead()} disabled={!draft.trim()} size="sm">
            {target.kind === 'new' ? 'Read' : target.kind === 'addPage' ? 'Add page' : 'Save'}
          </Button>
        </div>
      </div>
    </div>
  );
}
