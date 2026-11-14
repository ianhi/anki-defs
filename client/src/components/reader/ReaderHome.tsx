import { Camera, ClipboardPaste, FileText, Sparkles } from 'lucide-react';
import { useRouter } from '@/lib/router';
import { OptionTiles, type OptionTile } from '../ui/OptionTiles';
import { StoryLibrary } from './StoryLibrary';
import type { ReaderView } from './readerStore';

const OPTIONS: ReadonlyArray<OptionTile<Exclude<ReaderView, 'home'>>> = [
  {
    key: 'paste',
    title: 'Paste text',
    hint: 'Read a passage you already have',
    icon: ClipboardPaste,
  },
  { key: 'photo', title: 'Photo', hint: 'A book page, a word list, exercises', icon: Camera },
  { key: 'pdf', title: 'PDF', hint: 'Read a chapter or a scanned page', icon: FileText },
  { key: 'story', title: 'Write me a story', hint: 'A story from words you know', icon: Sparkles },
];

/**
 * The Reader's entry: four equal options, then the saved stories. Fixed layout (the
 * library box has a fixed height), so nothing moves while the library loads.
 */
export function ReaderHome() {
  const navigate = useRouter((s) => s.navigate);
  return (
    <div className="max-w-3xl mx-auto space-y-4">
      <OptionTiles options={OPTIONS} onSelect={(view) => navigate(`/reader/${view}`)} />
      <StoryLibrary />
    </div>
  );
}
