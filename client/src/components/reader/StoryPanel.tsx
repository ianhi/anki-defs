import { useState } from 'react';
import { Loader2, Sparkles } from 'lucide-react';
import { STORY_LENGTHS, STORY_LEVELS, STORY_TARGET_WORDS_MAX } from 'shared';
import type { StoryLength, StoryLevel, StoryRequest } from 'shared';
import { cn } from '@/lib/utils';
import { useSettingsStore } from '@/hooks/useSettings';
import { languageLabel } from '@/lib/languages';
import { useCardDestination } from '@/hooks/useCardDestination';
import { useLanguages } from '@/hooks/useAnki';
import { Button } from '../ui/Button';
import { Label } from '../ui/Label';
import { Input } from '../ui/Input';
import type { StoryGenerator } from './useStoryGenerator';

const PCT_CHOICES = [85, 90, 95];

const LEVEL_DESCRIPTIONS: Record<StoryLevel, string> = {
  A1: 'Very short sentences, present tense',
  A2: 'Simple sentences, past and future',
  B1: 'Everyday narrative, linked clauses',
  B2: 'Natural prose, varied grammar',
  C1: 'Idiomatic, complex sentences',
  C2: 'Literary, any register',
};

function parseTargetWords(text: string): string[] {
  return text
    .split(/[,;\n]+/)
    .map((w) => w.trim())
    .filter(Boolean)
    .slice(0, STORY_TARGET_WORDS_MAX);
}

interface ChipsProps<T extends number> {
  label: string;
  values: readonly T[];
  value: T;
  suffix: string;
  disabled: boolean;
  onChange: (v: T) => void;
}

function Chips<T extends number>({
  label,
  values,
  value,
  suffix,
  disabled,
  onChange,
}: ChipsProps<T>) {
  return (
    <div className="space-y-1">
      <Label>{label}</Label>
      <div className="flex gap-2" role="group" aria-label={label}>
        {values.map((v) => (
          <button
            key={v}
            type="button"
            disabled={disabled}
            aria-pressed={v === value}
            onClick={() => onChange(v)}
            className={cn(
              'h-8 min-w-14 rounded-md border px-3 text-xs transition-colors disabled:opacity-50',
              v === value
                ? 'bg-primary/15 border-border text-foreground'
                : 'bg-background border-border text-muted-foreground hover:bg-muted'
            )}
          >
            {v}
            {suffix}
          </button>
        ))}
      </div>
    </div>
  );
}

interface StoryPanelProps {
  generator: StoryGenerator;
}

/**
 * "Write me a story" form for the Reader's empty state. Fixed layout: every control is
 * always rendered, pending only swaps the button's icon, and the status line is a reserved
 * row, so nothing moves when a request starts or fails. The button is the only trigger.
 */
export function StoryPanel({ generator }: StoryPanelProps) {
  const { generate, isGenerating, error, lastRequest } = generator;
  const { deck: defaultDeck, language } = useCardDestination();
  const entries = useSettingsStore((s) => s.settings.languages);
  const { data: files } = useLanguages();
  const settingPct = useSettingsStore((s) => s.settings.storyTargetKnownPct);
  const settingLevel = useSettingsStore((s) => s.settings.storyLevel);
  const [length, setLength] = useState<StoryLength>(lastRequest?.lengthWords ?? 150);
  const [pct, setPct] = useState<number | null>(lastRequest?.targetKnownPct ?? null);
  const [level, setLevel] = useState<StoryLevel | null>(lastRequest?.level ?? null);
  const [topic, setTopic] = useState(lastRequest?.topic ?? '');
  const [wordsText, setWordsText] = useState(lastRequest?.targetWords?.join(', ') ?? '');

  // The story draws on every studied word of the language; new cards go to its Reader deck.
  const languageName = languageLabel(language, files, entries);
  const effectivePct = pct ?? settingPct;
  const effectiveLevel = level ?? settingLevel ?? 'A2';
  const pctChoices = PCT_CHOICES.includes(effectivePct)
    ? PCT_CHOICES
    : [...PCT_CHOICES, effectivePct].sort((a, b) => a - b);

  const onWrite = () => {
    if (isGenerating || !defaultDeck) return;
    const targetWords = parseTargetWords(wordsText);
    const request: StoryRequest = {
      deck: defaultDeck,
      lengthWords: length,
      targetKnownPct: effectivePct,
      level: effectiveLevel,
      ...(topic.trim() ? { topic: topic.trim() } : {}),
      ...(targetWords.length > 0 ? { targetWords } : {}),
    };
    generate(request);
  };

  return (
    <section className="space-y-3 rounded-md border border-border bg-card p-3" aria-label="Story">
      <div className="flex items-center gap-2 text-sm font-medium">
        <Sparkles className="h-4 w-4 text-muted-foreground" />
        Write me a story
      </div>
      <p className="text-xs text-muted-foreground">
        Uses the words you&apos;ve studied in{' '}
        <span className="text-foreground">{languageName}</span>. New cards go to{' '}
        <span className="text-foreground">{defaultDeck}</span>.
      </p>
      <div className="space-y-1">
        <Label>Level</Label>
        <div className="flex flex-wrap gap-2" role="group" aria-label="Level">
          {STORY_LEVELS.map((l) => (
            <button
              key={l}
              type="button"
              disabled={isGenerating}
              aria-pressed={l === effectiveLevel}
              onClick={() => setLevel(l)}
              className={cn(
                'h-8 min-w-11 rounded-md border px-3 text-xs transition-colors disabled:opacity-50',
                l === effectiveLevel
                  ? 'bg-primary/15 border-border text-foreground'
                  : 'bg-background border-border text-muted-foreground hover:bg-muted'
              )}
            >
              {l}
            </button>
          ))}
        </div>
        {/* Reserved line: the descriptor changes text, never height. */}
        <p className="min-h-4 text-xs text-muted-foreground">
          {LEVEL_DESCRIPTIONS[effectiveLevel]}
        </p>
      </div>
      <div className="flex flex-wrap gap-x-6 gap-y-3">
        <Chips
          label="Length (words)"
          values={STORY_LENGTHS}
          value={length}
          suffix=""
          disabled={isGenerating}
          onChange={setLength}
        />
        <Chips
          label="Words you know"
          values={pctChoices}
          value={effectivePct}
          suffix="%"
          disabled={isGenerating}
          onChange={setPct}
        />
      </div>
      <div className="space-y-1">
        <Label htmlFor="story-topic">Topic (optional)</Label>
        <Input
          id="story-topic"
          value={topic}
          maxLength={200}
          disabled={isGenerating}
          onChange={(e) => setTopic(e.target.value)}
          placeholder="e.g. a trip to the market"
        />
      </div>
      <div className="space-y-1">
        <Label htmlFor="story-words">
          Must-use words (optional, up to {STORY_TARGET_WORDS_MAX})
        </Label>
        <Input
          id="story-words"
          value={wordsText}
          disabled={isGenerating}
          onChange={(e) => setWordsText(e.target.value)}
          placeholder="comma-separated"
        />
      </div>
      <div className="flex items-center justify-between gap-3">
        <Button onClick={onWrite} disabled={isGenerating || !defaultDeck} size="sm">
          {isGenerating ? (
            <Loader2 className="mr-2 h-4 w-4 animate-spin" />
          ) : (
            <Sparkles className="mr-2 h-4 w-4" />
          )}
          Write me a story
        </Button>
        <span className="text-xs text-muted-foreground">1 AI call</span>
      </div>
      {/* Reserved status row: an error or the pending note never pushes content down. */}
      <p
        className={cn('min-h-10 text-xs', error ? 'text-destructive' : 'text-muted-foreground')}
        role={error ? 'alert' : undefined}
      >
        {error ?? (isGenerating ? 'Writing the story…' : '')}
      </p>
    </section>
  );
}
