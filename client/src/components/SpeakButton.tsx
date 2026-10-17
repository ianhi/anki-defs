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
  /** Settings voice preview: speak with exactly this voice (server only). */
  voice?: string;
  /** Externally blocked (e.g. a Play-all sequence is running). */
  disabled?: boolean;
}

/**
 * Pronounce button. Fires only on click; stays the same size while loading
 * (the spinner replaces the icon in the same box) and is disabled until the
 * request settles, so rapid clicks cannot start parallel paid calls.
 */
export function SpeakButton({
  text,
  language,
  seedText,
  title,
  className,
  voice,
  disabled = false,
}: SpeakButtonProps) {
  const ttsEnabled = useSettingsStore((s) => s.settings.ttsEnabled);
  const _ttsEffective = useSettingsStore((s) => s.settings._ttsEffective);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const busy = useRef(false);

  if (!hasTTS() && !ttsEnabled) return null;

  const onClick = () => {
    if (busy.current) return;
    busy.current = true;
    setLoading(true);
    setError(null);
    void speakText({
      text,
      language,
      seedText,
      voice,
      settings: { ttsEnabled, _ttsEffective },
    })
      .catch((err: unknown) => setError(err instanceof Error ? err.message : String(err)))
      .finally(() => {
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
      disabled={loading || disabled}
      title={error ?? title}
    >
      {loading ? (
        <Loader2 className="h-4 w-4 animate-spin" />
      ) : (
        <Volume2 className={error ? 'h-4 w-4 text-destructive' : 'h-4 w-4'} />
      )}
    </Button>
  );
}
