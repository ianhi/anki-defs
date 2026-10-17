import type { ComponentType } from 'react';
import { Camera, ClipboardPaste, Sparkles } from 'lucide-react';
import { Button } from '../ui/Button';
import { StoryLibrary } from './StoryLibrary';
import { useReaderStore, type ReaderView } from './readerStore';

const OPTIONS: Array<{
  view: Exclude<ReaderView, 'home'>;
  title: string;
  hint: string;
  icon: ComponentType<{ className?: string }>;
}> = [
  {
    view: 'paste',
    title: 'Paste text',
    hint: 'Read a passage you already have',
    icon: ClipboardPaste,
  },
  { view: 'photo', title: 'Photo of a page', hint: 'Take a picture of a book page', icon: Camera },
  { view: 'story', title: 'Write me a story', hint: 'A story from words you know', icon: Sparkles },
];

/**
 * The Reader's entry: three equal options, then the saved stories. Fixed layout (the
 * library box has a fixed height), so nothing moves while the library loads. Back here is
 * the only Back that leaves the Reader.
 */
export function ReaderHome({ onBack }: { onBack: () => void }) {
  const setView = useReaderStore((s) => s.setView);
  return (
    <div className="max-w-3xl mx-auto space-y-4">
      <div className="grid gap-3 sm:grid-cols-3">
        {OPTIONS.map(({ view, title, hint, icon: Icon }) => (
          <button
            key={view}
            type="button"
            onClick={() => setView(view)}
            className="flex min-h-20 items-center gap-3 rounded-md border border-border bg-card p-3 text-left transition-colors hover:bg-muted sm:flex-col sm:items-start sm:justify-center"
          >
            <Icon className="h-5 w-5 shrink-0 text-muted-foreground" />
            <span className="min-w-0">
              <span className="block text-sm font-medium">{title}</span>
              <span className="block text-xs text-muted-foreground">{hint}</span>
            </span>
          </button>
        ))}
      </div>
      <StoryLibrary />
      <div>
        <Button variant="ghost" size="sm" onClick={onBack}>
          Back
        </Button>
      </div>
    </div>
  );
}
