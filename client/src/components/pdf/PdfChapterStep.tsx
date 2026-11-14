import { useState } from 'react';
import type { PdfChapter } from 'shared';
import { Button } from '../ui/Button';
import type { ExtractedOutline } from '@/lib/pdf';

interface Props {
  outline: ExtractedOutline;
  /** Open one chapter in the Reader, a section at a time (free). */
  onRead: (chapterId: string) => void;
  /** Go on to scout and extract cards from these chapters (both ask for a tap and show cost). */
  onCards: (chapterIds: string[]) => void;
  /** Read by page instead, for a PDF whose embedded text is unreliable. */
  onPages: () => void;
}

export function PdfChapterStep({ outline, onRead, onCards, onPages }: Props) {
  const { chapters } = outline;
  const [picked, setPicked] = useState<Set<string>>(new Set());

  const toggle = (id: string) => {
    const next = new Set(picked);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setPicked(next);
  };

  const selectAll = () => setPicked(new Set(chapters.map((c) => c.id)));
  const selectNone = () => setPicked(new Set());

  return (
    <div className="space-y-4 max-w-2xl mx-auto">
      <p className="text-sm text-muted-foreground">
        {chapters.length} chapters found. Pick one to read, or several to make cards from.
      </p>

      <div className="flex gap-2 text-xs">
        <button className="text-primary underline" onClick={selectAll}>
          Select all
        </button>
        <button className="text-primary underline" onClick={selectNone}>
          Select none
        </button>
      </div>

      <div className="border border-border rounded-md divide-y divide-border max-h-[50vh] overflow-auto">
        {chapters.map((ch) => (
          <ChapterRow
            key={ch.id}
            chapter={ch}
            checked={picked.has(ch.id)}
            onToggle={() => toggle(ch.id)}
          />
        ))}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          disabled={picked.size !== 1}
          onClick={() => onRead([...picked][0] as string)}
        >
          Read this chapter
        </Button>
        <Button
          size="sm"
          variant="outline"
          disabled={picked.size === 0}
          onClick={() => onCards([...picked])}
        >
          Make cards from {picked.size} chapter{picked.size === 1 ? '' : 's'}
        </Button>
        <Button size="sm" variant="ghost" onClick={onPages}>
          Read by page instead
        </Button>
      </div>
      <p className="min-h-5 text-xs text-muted-foreground">
        {picked.size > 1 ? 'Reading takes one chapter at a time.' : ''}
      </p>
    </div>
  );
}

function ChapterRow({
  chapter,
  checked,
  onToggle,
}: {
  chapter: PdfChapter;
  checked: boolean;
  onToggle: () => void;
}) {
  return (
    <label className="flex items-center gap-3 p-3 cursor-pointer hover:bg-muted/50">
      <input type="checkbox" checked={checked} onChange={onToggle} />
      <div className="flex-1 min-w-0">
        <span className="font-medium">{chapter.title}</span>
        <span className="ml-2 text-xs text-muted-foreground">
          pp. {chapter.pageStart}
          {chapter.pageEnd !== chapter.pageStart ? `–${chapter.pageEnd}` : ''}
        </span>
        {chapter.sectionIds.length > 1 && (
          <span className="ml-2 text-xs text-muted-foreground">
            ({chapter.sectionIds.length} sections)
          </span>
        )}
      </div>
    </label>
  );
}
