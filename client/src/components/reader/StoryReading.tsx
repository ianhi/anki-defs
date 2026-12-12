import { useMemo } from 'react';
import { Loader2, Play, RefreshCw, Square } from 'lucide-react';
import type { StoryRequest, Text } from 'shared';
import { useSettingsStore } from '@/hooks/useSettings';
import { hasServerTts } from '@/lib/speech';
import { hasTTS } from '@/lib/tts';
import { formatEstimate } from '@/lib/utils';
import { Button } from '../ui/Button';
import { SpeakButton } from '../SpeakButton';
import type { KnownShare } from '@/lib/knownShare';
import type { ComprehensibilityCache } from './readerStore';
import type { StoryGenerator } from './useStoryGenerator';
import { useStoryAudio } from './useStoryAudio';

interface StoryReadingProps {
  /** A story Text: its one page holds the blank-line separated paragraphs. */
  text: Text;
  /** The deck in use, for "Try again". */
  deck: string;
  language: string;
  generator: StoryGenerator;
  /** The existing comprehensibility result for this passage (null while pending or off). */
  result: ComprehensibilityCache | null;
  /** Share of running words known, computed once in the Reader (null while pending or off). */
  knownShare: KnownShare | null;
  isChecking: boolean;
}

/** The inputs a "Try again" repeats: this session's request, else rebuilt from the saved story. */
function requestFor(text: Text, deck: string, last: StoryRequest | null): StoryRequest {
  const story = text.story;
  if (!story) throw new Error('Not a story');
  if (last && last.lengthWords === story.lengthWords && last.level === story.level) return last;
  return {
    deck,
    lengthWords: story.lengthWords,
    targetKnownPct: story.targetKnownPct,
    level: story.level,
    ...(story.topic ? { topic: story.topic } : {}),
    ...(story.targetWords?.length ? { targetWords: story.targetWords } : {}),
  };
}

/**
 * Header above a generated story in the reading view: title, "N% known, M new words" from
 * the comprehensibility check, the glossed new words, per-paragraph audio and Try again.
 * Paragraphs come from the stored story, not from the Reader's sentence tokenizer.
 */
export function StoryReading({
  text,
  deck,
  language,
  generator,
  result,
  knownShare,
  isChecking,
}: StoryReadingProps) {
  const ttsEnabled = useSettingsStore((s) => s.settings.ttsEnabled);
  const _ttsEffective = useSettingsStore((s) => s.settings._ttsEffective);
  const story = text.story;
  const paragraphs = useMemo(() => (text.pages[0]?.content ?? '').split(/\n\s*\n/), [text]);
  const speechSettings = useMemo(
    () => ({ ttsEnabled, _ttsEffective }),
    [ttsEnabled, _ttsEffective]
  );
  const audio = useStoryAudio({ paragraphs, language, settings: speechSettings });
  const canPlayAll = hasServerTts(speechSettings, language) || hasTTS();
  const { generate, isGenerating, error, lastRequest } = generator;
  // One list for the chips and the count: the check's result once it lands; until then the
  // code-decided list saved with the story (same rules, minus words that need a lemmatize).
  const newWords = result?.newWords ?? story?.newWords ?? [];

  return (
    <section className="space-y-3 rounded-md border border-border bg-card p-3" aria-label="Story">
      <div className="space-y-0.5">
        <h2 className="text-base font-semibold">{text.title}</h2>
        <p className="min-h-5 text-sm text-muted-foreground">{text.titleTranslation}</p>
        <p className="text-xs text-muted-foreground">
          Level {story?.level} · {story?.lengthWords} words
        </p>
      </div>

      {/* Reserved line: the readout fills in when the comprehension check lands. */}
      <p className="flex min-h-5 items-center gap-2 text-sm">
        {result && knownShare ? (
          <span>
            {knownShare.pct}% of words known · {newWords.length} new words{' '}
            <span className="text-muted-foreground">(target {story?.targetKnownPct}%)</span>
          </span>
        ) : (
          <span className="flex items-center gap-2 text-muted-foreground">
            {isChecking && <Loader2 className="h-3 w-3 animate-spin" />}
            {isChecking ? 'Checking how much you know…' : ''}
          </span>
        )}
      </p>

      {newWords.length > 0 && (
        <ul className="flex flex-wrap gap-1.5" aria-label="New words">
          {newWords.map((w) => (
            <li
              key={w.word}
              className="rounded-full border border-border bg-muted px-2 py-0.5 text-xs"
            >
              <span className="font-medium">{w.word}</span>
              <span className="text-muted-foreground"> {w.gloss}</span>
            </li>
          ))}
        </ul>
      )}

      <div className="flex flex-wrap items-center gap-1.5" aria-label="Audio">
        <span className="text-xs text-muted-foreground pr-1">Listen:</span>
        {paragraphs.map((p, i) => (
          <span key={i} className="inline-flex items-center">
            <SpeakButton
              text={p}
              language={language}
              seedText={paragraphs[0] ?? p}
              title={`Play paragraph ${i + 1}`}
              className="h-8 w-8"
              disabled={audio.isPlaying}
            />
            <span className="-ml-1 text-xs text-muted-foreground">{i + 1}</span>
          </span>
        ))}
        {canPlayAll &&
          (audio.isPlaying ? (
            <Button variant="outline" size="sm" className="min-w-28" onClick={audio.stop}>
              <Square className="mr-1 h-3 w-3" />
              Stop ({(audio.playingIndex ?? 0) + 1}/{paragraphs.length})
            </Button>
          ) : (
            <Button
              variant="outline"
              size="sm"
              className="min-w-28"
              onClick={() => void audio.playAll()}
            >
              <Play className="mr-1 h-3 w-3" />
              Play all
              {audio.estimate !== null && (
                <span className="ml-1 text-muted-foreground">
                  · up to {formatEstimate(audio.estimate)}
                </span>
              )}
            </Button>
          ))}
      </div>
      <p className="min-h-4 text-xs text-destructive" role={audio.error ? 'alert' : undefined}>
        {audio.error ?? ''}
      </p>

      <div className="flex items-center justify-between gap-3">
        <Button
          variant="outline"
          size="sm"
          disabled={isGenerating}
          onClick={() => generate(requestFor(text, deck, lastRequest))}
        >
          {isGenerating ? (
            <Loader2 className="mr-2 h-4 w-4 animate-spin" />
          ) : (
            <RefreshCw className="mr-2 h-4 w-4" />
          )}
          Try again
        </Button>
        <span className="text-xs text-muted-foreground">1 AI call</span>
      </div>
      <p className="min-h-4 text-xs text-destructive" role={error ? 'alert' : undefined}>
        {error ?? ''}
      </p>
    </section>
  );
}
