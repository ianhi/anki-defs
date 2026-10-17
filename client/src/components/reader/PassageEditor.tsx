import { BookOpen } from 'lucide-react';
import { Button } from '../ui/Button';
import { MismatchBanner } from './ReaderControls';
import { useReaderStore } from './readerStore';
import type { useComprehensibility } from './useComprehensibility';

interface PassageEditorProps {
  comprehension: ReturnType<typeof useComprehensibility>;
  mismatchMessage: string | null;
  onRead: () => void;
}

/** "Paste text" sub-view (also where a photo's transcription is reviewed). Back goes to the Reader home. */
export function PassageEditor({ comprehension, mismatchMessage, onRead }: PassageEditorProps) {
  const passage = useReaderStore((s) => s.passage);
  const setPassage = useReaderStore((s) => s.setPassage);
  const setView = useReaderStore((s) => s.setView);

  return (
    <div className="max-w-3xl mx-auto space-y-4">
      <div className="flex items-center gap-2 text-muted-foreground">
        <BookOpen className="h-4 w-4" />
        <span className="text-sm">
          Paste a passage in your target language, then tap any word for a definition.
        </span>
      </div>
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
        value={passage}
        onChange={(e) => setPassage(e.target.value)}
        placeholder="Paste text here…"
        className="w-full min-h-[40vh] p-3 rounded-md border border-input bg-background text-base leading-relaxed resize-y focus:outline-none focus:ring-2 focus:ring-ring"
      />
      <div className="flex items-center justify-between gap-2">
        <Button variant="ghost" size="sm" onClick={() => setView('home')}>
          Back
        </Button>
        <div className="flex items-center gap-2">
          {passage && (
            <Button variant="ghost" size="sm" onClick={() => setPassage('')} title="Clear passage">
              Clear
            </Button>
          )}
          <Button onClick={onRead} disabled={!passage.trim()} size="sm">
            Read
          </Button>
        </div>
      </div>
    </div>
  );
}
