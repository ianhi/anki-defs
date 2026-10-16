import { useRef, useState } from 'react';
import { Loader2, Volume2 } from 'lucide-react';
import { useSettingsStore } from '@/hooks/useSettings';
import { speakText } from '@/lib/speech';
import { hasTTS } from '@/lib/tts';
import { Button } from './ui/Button';

interface SpeakButtonProps {
  text: string;
  language: string;
  /** The note's first audio text (word or cloze sentence); keeps the voice stable. */
  seedText: string;
  title: string;
  className?: string;
}

/**
 * Pronounce button. Fires only on click; stays the same size while loading
 * (the spinner replaces the icon in the same box) and is disabled until the
 * request settles, so rapid clicks cannot start parallel paid calls.
 */
export function SpeakButton({ text, language, seedText, title, className }: SpeakButtonProps) {
  const ttsEnabled = useSettingsStore((s) => s.settings.ttsEnabled);
  const ttsProviderByLanguage = useSettingsStore((s) => s.settings.ttsProviderByLanguage);
  const [loading, setLoading] = useState(false);
  const busy = useRef(false);

  if (!hasTTS() && !ttsEnabled) return null;

  const onClick = () => {
    if (busy.current) return;
    busy.current = true;
    setLoading(true);
    void speakText({
      text,
      language,
      seedText,
      settings: { ttsEnabled, ttsProviderByLanguage },
    }).finally(() => {
      busy.current = false;
      setLoading(false);
    });
  };

  return (
    <Button
      variant="ghost"
      size="icon"
      className={className ?? 'h-7 w-7'}
      onClick={onClick}
      disabled={loading}
      title={title}
    >
      {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Volume2 className="h-4 w-4" />}
    </Button>
  );
}
