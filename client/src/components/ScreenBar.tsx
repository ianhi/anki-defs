import { ArrowLeft } from 'lucide-react';
import { useRouter } from '@/lib/router';
import { Button } from './ui/Button';

/** Names match the option tiles and the help page (interaction guidelines: one name per thing). */
const TITLES: Record<string, string> = {
  '/reader': 'Reader',
  '/reader/paste': 'Paste text',
  '/reader/photo': 'Photo',
  '/reader/photo/words': 'Vocabulary list → cards',
  '/reader/photo/exercises': 'Fill-in-the-blanks → cards',
  '/reader/pdf': 'PDF',
  '/reader/pdf/cards': 'Cards from a PDF',
  '/reader/story': 'Write me a story',
  '/reader/read': 'Reading',
  '/reader/read/paste': 'Page text',
  '/reader/read/photo': 'Add photos',
};

/**
 * The one in-app Back: a slim bar under the header on every screen but Chat, full-size Back
 * at the top left and the screen's name. Back goes up one level, the same as the browser's
 * or phone's Back (lib/router.ts).
 */
export function ScreenBar() {
  const path = useRouter((s) => s.path);
  const up = useRouter((s) => s.up);
  if (path === '/') return null;
  return (
    <div className="flex items-center gap-2 px-2 h-11 border-b border-border bg-background flex-shrink-0">
      <Button variant="ghost" onClick={up} className="h-9 px-2 gap-1">
        <ArrowLeft className="h-5 w-5" />
        Back
      </Button>
      <span className="text-sm font-medium text-muted-foreground truncate">{TITLES[path]}</span>
    </div>
  );
}
