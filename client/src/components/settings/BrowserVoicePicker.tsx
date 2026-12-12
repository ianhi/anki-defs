import { useState, type ChangeEvent } from 'react';
import { Volume2 } from 'lucide-react';
import { useSettingsStore } from '@/hooks/useSettings';
import { getVoicesForLanguage, setVoiceByName, getCurrentVoiceName, speak } from '@/lib/tts';
import { Select } from '../ui/Select';
import { Label } from '../ui/Label';
import { Button } from '../ui/Button';
import { primaryLanguage } from '@/lib/languages';

/** Picks the BROWSER (SpeechSynthesis) voice used when no cloud provider applies. */
const TTS_PREVIEW_TEXT_BY_PREFIX: Record<string, string> = {
  bn: 'আমি বাজারে যাচ্ছি।',
  es: 'Hola, ¿cómo estás?',
  hi: 'नमस्ते, आप कैसे हैं?',
  ta: 'வணக்கம், எப்படி இருக்கிறீர்கள்?',
  fr: 'Bonjour, comment ça va?',
  de: 'Hallo, wie geht es dir?',
  ja: 'こんにちは、お元気ですか？',
  zh: '你好，你好吗？',
  ar: 'مرحبا، كيف حالك؟',
};

function previewTextFor(lang: string): string {
  const prefix = lang.split('-')[0]?.toLowerCase() ?? '';
  return TTS_PREVIEW_TEXT_BY_PREFIX[prefix] ?? 'Hello, how are you?';
}

export function BrowserVoicePicker() {
  const activeLang = useSettingsStore((s) => primaryLanguage(s.settings));
  const voices = getVoicesForLanguage(activeLang);
  const [selectedVoice, setSelectedVoice] = useState(getCurrentVoiceName(activeLang) ?? '');
  const previewText = previewTextFor(activeLang);

  if (voices.length === 0) {
    return (
      <div className="space-y-2">
        <Label>Text-to-speech voice</Label>
        <p className="text-xs text-muted-foreground">
          No installed voice found for <span className="font-medium">{activeLang}</span>. Speech
          will fall back to whatever the OS chooses (often robotic). Install a system voice for this
          language, or set up cloud TTS in a future release.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-2">
      <Label htmlFor="tts-voice">Text-to-speech voice ({activeLang})</Label>
      <div className="flex gap-2 items-center">
        <Select
          id="tts-voice"
          value={selectedVoice}
          onChange={(e: ChangeEvent<HTMLSelectElement>) => {
            setVoiceByName(activeLang, e.target.value);
            setSelectedVoice(e.target.value);
          }}
          className="flex-1"
        >
          {voices.map((v) => (
            <option key={v.name} value={v.name}>
              {v.name} ({v.lang})
            </option>
          ))}
        </Select>
        <Button
          variant="outline"
          size="icon"
          onClick={() => void speak(previewText, activeLang).catch(() => {})}
          title="Preview voice"
        >
          <Volume2 className="h-4 w-4" />
        </Button>
      </div>
      <p className="text-xs text-muted-foreground">Preview: &ldquo;{previewText}&rdquo;</p>
    </div>
  );
}
