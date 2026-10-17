import { Camera, ClipboardPaste, Sparkles } from 'lucide-react';
import { Button } from '../ui/Button';
import { OptionTiles, type OptionTile } from '../ui/OptionTiles';
import { StoryLibrary } from './StoryLibrary';
import { useReaderStore, type ReaderView } from './readerStore';

const OPTIONS: ReadonlyArray<OptionTile<Exclude<ReaderView, 'home'>>> = [
  {
    key: 'paste',
    title: 'Paste text',
    hint: 'Read a passage you already have',
    icon: ClipboardPaste,
  },
  { key: 'photo', title: 'Photo of a page', hint: 'Take a picture of a book page', icon: Camera },
  { key: 'story', title: 'Write me a story', hint: 'A story from words you know', icon: Sparkles },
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
      <OptionTiles options={OPTIONS} onSelect={setView} />
      <StoryLibrary />
      <div>
        <Button variant="ghost" size="sm" onClick={onBack}>
          Back
        </Button>
      </div>
    </div>
  );
}
