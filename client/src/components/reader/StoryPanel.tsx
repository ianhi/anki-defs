import { useState } from 'react';
import { Loader2, Sparkles } from 'lucide-react';
import type { StoryLength, StoryRequest } from 'shared';
import { cn } from '@/lib/utils';
import { useSettingsStore } from '@/hooks/useSettings';
import { useDecks } from '@/hooks/useAnki';
import { Button } from '../ui/Button';
import { Label } from '../ui/Label';
import { Input } from '../ui/Input';
import { Select } from '../ui/Select';
import type { StoryGenerator } from './useStoryGenerator';

const LENGTHS: StoryLength[] = [80, 150, 300];
const PCT_CHOICES = [85, 90, 95];
const MAX_TARGET_WORDS = 10;

function parseTargetWords(text: string): string[] {
  return text
    .split(/[,;\n]+/)
    .map((w) => w.trim())
    .filter(Boolean)
    .slice(0, MAX_TARGET_WORDS);
}

interface ChipsProps<T extends number> {
  label: string;
  values: T[];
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
  const defaultDeck = useSettingsStore((s) => s.settings.defaultDeck);
  const settingPct = useSettingsStore((s) => s.settings.storyTargetKnownPct);
  const { data: decks } = useDecks();

  const [deck, setDeck] = useState<string | null>(lastRequest?.deck ?? null);
  const [length, setLength] = useState<StoryLength>(lastRequest?.lengthWords ?? 150);
  const [pct, setPct] = useState<number | null>(lastRequest?.targetKnownPct ?? null);
  const [topic, setTopic] = useState(lastRequest?.topic ?? '');
  const [wordsText, setWordsText] = useState(lastRequest?.targetWords?.join(', ') ?? '');

  const effectiveDeck = deck ?? defaultDeck;
  const effectivePct = pct ?? settingPct;
  const pctChoices = PCT_CHOICES.includes(effectivePct)
    ? PCT_CHOICES
    : [...PCT_CHOICES, effectivePct].sort((a, b) => a - b);
  const deckOptions = decks?.includes(effectiveDeck) ? decks : [effectiveDeck, ...(decks ?? [])];

  const onWrite = () => {
    if (isGenerating || !effectiveDeck) return;
    const targetWords = parseTargetWords(wordsText);
    const request: StoryRequest = {
      deck: effectiveDeck,
      lengthWords: length,
      targetKnownPct: effectivePct,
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
      <div className="space-y-1">
        <Label htmlFor="story-deck">Deck</Label>
        <Select
          id="story-deck"
          value={effectiveDeck}
          disabled={isGenerating}
          onChange={(e) => setDeck(e.target.value)}
        >
          {deckOptions.map((d) => (
            <option key={d} value={d}>
              {d}
            </option>
          ))}
        </Select>
      </div>
      <div className="flex flex-wrap gap-x-6 gap-y-3">
        <Chips
          label="Length (words)"
          values={LENGTHS}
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
        <Label htmlFor="story-words">Must-use words (optional, up to {MAX_TARGET_WORDS})</Label>
        <Input
          id="story-words"
          value={wordsText}
          disabled={isGenerating}
          onChange={(e) => setWordsText(e.target.value)}
          placeholder="comma-separated"
        />
      </div>
      <div className="flex items-center justify-between gap-3">
        <Button onClick={onWrite} disabled={isGenerating || !effectiveDeck} size="sm">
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
        {error ?? (isGenerating ? 'Writing your story, this takes a few seconds…' : '')}
      </p>
    </section>
  );
}
