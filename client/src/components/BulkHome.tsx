import { Camera, FileText, PenLine } from 'lucide-react';
import { OptionTiles, type OptionTile } from './ui/OptionTiles';

export type BulkSource = 'words' | 'exercises' | 'pdf';

const OPTIONS: ReadonlyArray<OptionTile<BulkSource>> = [
  { key: 'words', title: 'Word list photo', hint: 'A vocabulary list → cards', icon: Camera },
  {
    key: 'exercises',
    title: 'Exercise photo',
    hint: 'Textbook fill-in-the-blank → cloze cards',
    icon: PenLine,
  },
  { key: 'pdf', title: 'PDF', hint: 'Chapters of a book → cards', icon: FileText },
];

/** Bulk's entry: three equal sources. */
export function BulkHome({ onSelect }: { onSelect: (source: BulkSource) => void }) {
  return (
    <div className="flex-1 overflow-y-auto p-4 sm:p-6">
      <div className="max-w-3xl mx-auto space-y-4">
        <p className="text-sm text-muted-foreground">Make many cards at once from a source.</p>
        <OptionTiles options={OPTIONS} onSelect={onSelect} />
      </div>
    </div>
  );
}
