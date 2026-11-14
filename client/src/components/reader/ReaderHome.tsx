import { Camera, ClipboardPaste, FileText, Sparkles } from 'lucide-react';
import { useRouter } from '@/lib/router';
import { OptionTiles, type OptionTile } from '../ui/OptionTiles';
import { TextLibrary } from './TextLibrary';
import { useReaderStore } from './readerStore';
import type { ReaderView } from './readerStore';

const OPTIONS: ReadonlyArray<OptionTile<Exclude<ReaderView, 'home'>>> = [
  {
    key: 'paste',
    title: 'Paste text',
    hint: 'Type or paste',
    icon: ClipboardPaste,
  },
  { key: 'photo', title: 'Photo', hint: 'A page, a word list', icon: Camera },
  { key: 'pdf', title: 'PDF', hint: 'A chapter or a scan', icon: FileText },
  { key: 'story', title: 'Write me a story', hint: 'From words you know', icon: Sparkles },
];

/**
 * The Reader's entry: four equal options, then the saved stories. Fixed layout (the
 * library box has a fixed height), so nothing moves while the library loads.
 */
export function ReaderHome() {
  const navigate = useRouter((s) => s.navigate);
  return (
    <div className="max-w-3xl mx-auto space-y-4">
      <OptionTiles
        options={OPTIONS}
        onSelect={(view) => {
          if (view === 'paste') useReaderStore.getState().startPaste();
          navigate(`/reader/${view}`);
        }}
      />
      <TextLibrary />
    </div>
  );
}
