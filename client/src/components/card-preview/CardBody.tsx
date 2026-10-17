import type React from 'react';
import type { CardPreview as CardPreviewType } from 'shared';
import { stripHtml } from '@/lib/utils';
import { ChevronDown, ChevronUp } from 'lucide-react';
import { CardContent } from '../ui/Card';
import { SpeakButton } from '../SpeakButton';

// Highlight **word** markers in the example sentence
function highlightBoldMarkers(sentence: string): React.ReactNode {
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

interface CardBodyProps {
  preview: CardPreviewType;
  alreadyExists: boolean;
  showExisting: boolean;
  onToggleExisting: () => void;
  cardLanguage: string;
  audioSeed: string;
}

/** Everything between the title row and the footer: existing-card note, native definition, example. */
export function CardBody({
  preview,
  alreadyExists,
  showExisting,
  onToggleExisting,
  cardLanguage,
  audioSeed,
}: CardBodyProps) {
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
      {preview.exampleSentence && (
        <CardContent className="pb-1.5 pt-0 sm:pb-2 px-3 sm:px-6">
          <div className="flex items-start gap-1">
            <button
              type="button"
              className="text-sm sm:text-base text-left cursor-pointer hover:text-primary transition-colors"
              onClick={() => setInput(preview.exampleSentence)}
              title="Use sentence as input"
            >
              {highlightBoldMarkers(preview.exampleSentence)}
            </button>
            <SpeakButton
              text={preview.exampleSentence}
              language={cardLanguage}
              seedText={audioSeed}
              title="Listen"
              className="h-7 w-7 flex-shrink-0 mt-0.5"
            />
          </div>
          {preview.sentenceTranslation && (
            <p className="text-sm sm:text-base text-muted-foreground">
              {preview.sentenceTranslation}
            </p>
          )}
        </CardContent>
      )}
    </>
  );
}
