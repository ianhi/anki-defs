import { useState, type ReactNode } from 'react';
import type { CardPreview as CardPreviewType } from 'shared';
import { cn, stripHtml } from '@/lib/utils';
import { focusOnlyToken, parseWordTokens } from '@/lib/focus';
import { Check, ChevronDown, ChevronUp, Loader2, Scissors } from 'lucide-react';
import { CardContent } from '../ui/Card';
import { SpeakButton } from '../SpeakButton';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';

// Highlight **word** markers in the example sentence
function highlightBoldMarkers(sentence: string): ReactNode {
  if (!sentence) return sentence;

  const parts = sentence.split(/(\*\*[^*]+\*\*)/g);

  return (
    <>
      {parts.map((part, i) => {
        const match = part.match(/^\*\*([^*]+)\*\*$/);
        return match ? (
          <mark
            key={i}
            className="bg-yellow-200 dark:bg-yellow-500/30 dark:text-yellow-200 px-0.5 rounded"
          >
            {match[1]}
          </mark>
        ) : (
          <span key={i}>{part}</span>
        );
      })}
    </>
  );
}

function ExistingCardContent({ card }: { card: NonNullable<CardPreviewType['existingCard']> }) {
  return (
    <div className="mt-1.5 p-2 rounded bg-yellow-50 dark:bg-yellow-950 border border-yellow-200 dark:border-yellow-800 text-xs sm:text-sm space-y-0.5">
      <p>
        <span className="font-semibold">{stripHtml(card.word)}</span>
        <span className="text-muted-foreground"> — </span>
        {stripHtml(card.definition)}
      </p>
      {card.exampleSentence && (
        <p className="text-muted-foreground">{stripHtml(card.exampleSentence)}</p>
      )}
      {card.sentenceTranslation && (
        <p className="text-muted-foreground italic">{stripHtml(card.sentenceTranslation)}</p>
      )}
    </div>
  );
}

function setInput(text: string) {
  window.dispatchEvent(new globalThis.CustomEvent('setInput', { detail: text }));
}

interface SentenceProps {
  sentence: string;
  translation: string;
  cardLanguage: string;
  audioSeed: string;
}

/**
 * A card sentence whose words are each a tap target: a tap puts the sentence in the chat input
 * with the focus on that word (not on the card's word). It only fills the input; nothing is sent.
 */
function TappableSentence({ sentence }: { sentence: string }) {
  const tokens = parseWordTokens(sentence);
  const parts: ReactNode[] = [];
  let pos = 0;
  tokens.forEach((token, i) => {
    if (token.start > pos) parts.push(sentence.slice(pos, token.start));
    parts.push(
      <button
        key={token.start}
        type="button"
        className="cursor-pointer rounded hover:text-primary transition-colors"
        onClick={() => setInput(focusOnlyToken(sentence, i))}
        title={`Look up "${token.word}" in this sentence`}
      >
        {token.highlighted ? highlightBoldMarkers(token.raw) : token.word}
      </button>
    );
    pos = token.end;
  });
  if (pos < sentence.length) parts.push(sentence.slice(pos));
  return <p className="text-sm sm:text-base text-left">{parts}</p>;
}

/** One example sentence with its listen button and translation. */
function SentenceLine({ sentence, translation, cardLanguage, audioSeed }: SentenceProps) {
  return (
    <div>
      <div className="flex items-start gap-1">
        <TappableSentence sentence={sentence} />
        <SpeakButton
          text={sentence}
          language={cardLanguage}
          seedText={audioSeed}
          title="Listen"
          className="h-7 w-7 flex-shrink-0 mt-0.5"
        />
      </div>
      {translation && <p className="text-sm sm:text-base text-muted-foreground">{translation}</p>}
    </div>
  );
}

/**
 * A labeled box around one of the two sentences a card can use. The chosen box says "On card";
 * the other offers "Use this". Same border width and a fixed-height label row either way, so
 * switching never shifts the layout.
 */
function SentenceChoice({
  label,
  chosen,
  onChoose,
  children,
  ...sentence
}: SentenceProps & {
  label: string;
  chosen: boolean;
  onChoose?: () => void;
  children?: ReactNode;
}) {
  return (
    <div
      className={cn(
        'rounded-md border p-2',
        chosen ? 'border-primary bg-primary/5' : 'border-border'
      )}
    >
      <div className="flex items-center justify-between h-7 text-xs">
        <span className="font-medium text-muted-foreground">{label}</span>
        {chosen ? (
          <span className="flex items-center gap-1 font-medium text-primary">
            <Check className="h-3.5 w-3.5" />
            On card
          </span>
        ) : (
          <Button
            variant="outline"
            size="sm"
            className="h-7 px-2"
            onClick={onChoose}
            disabled={!onChoose}
          >
            Use this
          </Button>
        )}
      </div>
      <SentenceLine {...sentence} />
      {children}
    </div>
  );
}

/** A shortened sentence (from the lookup or re-made) and the paid "shorten" action. */
export interface ShortenState {
  sentence: string;
  translation: string;
  isShortening: boolean;
  error: string | null;
  /** Estimated cost label for one call, e.g. "~$0.001"; null when the model is unpriced. */
  cost: string | null;
  /** Absent once the card is added or queued. */
  onShorten?: (note?: string) => void;
}

// Sentences with fewer words get no "Shorten" button (nothing worth cutting).
const SHORTEN_OFFER_MIN_WORDS = 7;

/**
 * Optional hint + the "Shorten" button (one paid call per tap, disabled while running) and a
 * status line that always keeps its height, so an error never shifts the card.
 */
function ShortenControls({ label, shorten }: { label: string; shorten: ShortenState }) {
  const [note, setNote] = useState('');
  const { isShortening, error, cost, onShorten } = shorten;
  return (
    <div className="mt-2 space-y-1">
      <div className="flex items-center gap-1.5">
        <Input
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="Hint (optional)"
          className="h-7 text-xs px-2"
          maxLength={300}
          disabled={isShortening}
        />
        <Button
          variant="outline"
          size="sm"
          className="h-7 px-2 flex-shrink-0 gap-1"
          disabled={isShortening}
          onClick={() => onShorten?.(note.trim() || undefined)}
        >
          {isShortening ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <Scissors className="h-3.5 w-3.5" />
          )}
          {label}
          {cost && <span className="text-muted-foreground">{cost}</span>}
        </Button>
      </div>
      <p className="min-h-4 text-xs text-destructive">{error}</p>
    </div>
  );
}

interface CardBodyProps {
  preview: CardPreviewType;
  alreadyExists: boolean;
  showExisting: boolean;
  onToggleExisting: () => void;
  cardLanguage: string;
  audioSeed: string;
  /** Whether the shortened sentence (not the original) goes on the card. */
  shortened: boolean;
  /** Choose the sentence; absent once the card is added or queued. */
  onChooseShortened?: (shortened: boolean) => void;
  shorten: ShortenState;
}

/** Everything between the title row and the footer: existing-card note, native definition, example. */
export function CardBody({
  preview,
  alreadyExists,
  showExisting,
  onToggleExisting,
  cardLanguage,
  audioSeed,
  shortened,
  onChooseShortened,
  shorten,
}: CardBodyProps) {
  const offerShorten =
    !!shorten.onShorten &&
    preview.exampleSentence.split(/\s+/).filter(Boolean).length >= SHORTEN_OFFER_MIN_WORDS;
  return (
    <>
      {preview.existingCard && alreadyExists && (
        <div className="px-3 sm:px-6 pt-0 pb-1">
          <button
            className="text-xs text-muted-foreground hover:text-foreground transition-colors flex items-center gap-1"
            onClick={onToggleExisting}
          >
            {showExisting ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
            {showExisting ? 'Hide' : 'Show'} existing card
          </button>
          {showExisting && <ExistingCardContent card={preview.existingCard} />}
        </div>
      )}
      {preview.nativeDefinition && (
        <div className="px-3 sm:px-6 pt-0 pb-0.5">
          <button
            type="button"
            className="text-sm text-muted-foreground hover:text-foreground transition-colors text-left cursor-pointer"
            onClick={() => setInput(preview.nativeDefinition ?? '')}
            title="Use as input"
          >
            {preview.nativeDefinition}
          </button>
        </div>
      )}
      {shorten.sentence ? (
        <CardContent className="pb-1.5 pt-0 sm:pb-2 px-3 sm:px-6 space-y-2">
          <SentenceChoice
            label="Original (from the text)"
            sentence={preview.exampleSentence}
            translation={preview.sentenceTranslation}
            chosen={!shortened}
            onChoose={onChooseShortened && (() => onChooseShortened(false))}
            cardLanguage={cardLanguage}
            audioSeed={audioSeed}
          />
          <SentenceChoice
            label="Shortened"
            sentence={shorten.sentence}
            translation={shorten.translation}
            chosen={shortened}
            onChoose={onChooseShortened && (() => onChooseShortened(true))}
            cardLanguage={cardLanguage}
            audioSeed={audioSeed}
          >
            {shorten.onShorten && <ShortenControls label="Shorten again" shorten={shorten} />}
          </SentenceChoice>
        </CardContent>
      ) : (
        preview.exampleSentence && (
          <CardContent className="pb-1.5 pt-0 sm:pb-2 px-3 sm:px-6">
            <SentenceLine
              sentence={preview.exampleSentence}
              translation={preview.sentenceTranslation}
              cardLanguage={cardLanguage}
              audioSeed={audioSeed}
            />
            {offerShorten && <ShortenControls label="Shorten" shorten={shorten} />}
          </CardContent>
        )
      )}
    </>
  );
}
