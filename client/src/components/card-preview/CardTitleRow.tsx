import { Check, Loader2, Pencil, RefreshCw, X } from 'lucide-react';
import type { CardPreview as CardPreviewType } from 'shared';
import { CardHeader, CardTitle } from '../ui/Card';
import { Button } from '../ui/Button';
import { Badge } from '../ui/Badge';
import { SpeakButton } from '../SpeakButton';

interface CardTitleRowProps {
  preview: CardPreviewType;
  currentWord: string;
  currentDefinition: string;
  cardLanguage: string;
  audioSeed: string;
  isEditing: boolean;
  isRelemmatizing: boolean;
  /** Edit and dismiss are hidden once the card is added or queued. */
  canModify: boolean;
  onEditWord: (word: string) => void;
  onEditDefinition: (definition: string) => void;
  onSetEditing: (editing: boolean) => void;
  onRelemmatize: () => void;
  onDismiss: () => void;
}

/** Card header: word + definition (or their inline editors), pronounce, edit and dismiss. */
export function CardTitleRow({
  preview,
  currentWord,
  currentDefinition,
  cardLanguage,
  audioSeed,
  isEditing,
  isRelemmatizing,
  canModify,
  onEditWord,
  onEditDefinition,
  onSetEditing,
  onRelemmatize,
  onDismiss,
}: CardTitleRowProps) {
  return (
    <CardHeader className="pb-1.5 pt-2.5 sm:pb-2 sm:pt-3 px-3 sm:px-6">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-1.5 sm:gap-2 flex-wrap min-w-0">
          {isEditing ? (
            <>
              <input
                type="text"
                value={currentWord}
                onChange={(e) => onEditWord(e.target.value)}
                className="text-base sm:text-lg font-semibold bg-muted border border-input rounded px-2 py-0.5 w-28 sm:w-32"
                autoFocus
              />
              <span className="text-muted-foreground">—</span>
              <input
                type="text"
                value={currentDefinition}
                onChange={(e) => onEditDefinition(e.target.value)}
                className="text-sm sm:text-base bg-muted border border-input rounded px-2 py-0.5 w-36 sm:w-48"
              />
              <Button
                variant="ghost"
                size="sm"
                className="h-6 text-xs"
                onClick={() => onSetEditing(false)}
              >
                <Check className="h-3 w-3" />
              </Button>
              <Button
                variant="ghost"
                size="sm"
                className="h-6 text-xs"
                onClick={onRelemmatize}
                disabled={isRelemmatizing}
                title="Ask AI for correct dictionary form"
              >
                {isRelemmatizing ? (
                  <Loader2 className="h-3 w-3 animate-spin" />
                ) : (
                  <RefreshCw className="h-3 w-3" />
                )}
              </Button>
            </>
          ) : (
            <>
              <div className="flex items-center gap-1.5">
                <CardTitle className="text-lg sm:text-xl">{currentWord}</CardTitle>
                <SpeakButton
                  text={currentWord}
                  language={cardLanguage}
                  seedText={audioSeed}
                  title="Pronounce"
                />
                {canModify && (
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-5 w-5"
                    onClick={() => onSetEditing(true)}
                    title="Edit word or definition"
                  >
                    <Pencil className="h-3 w-3" />
                  </Button>
                )}
              </div>
              <span className="text-sm sm:text-base w-full">{currentDefinition}</span>
            </>
          )}
          {preview.spellingCorrection && (
            <Badge variant="outline" className="border-blue-500 text-blue-600 dark:text-blue-400">
              {preview.spellingCorrection}
            </Badge>
          )}
        </div>
        {canModify && (
          <Button variant="ghost" size="icon" className="h-6 w-6 flex-shrink-0" onClick={onDismiss}>
            <X className="h-4 w-4" />
          </Button>
        )}
      </div>
    </CardHeader>
  );
}
