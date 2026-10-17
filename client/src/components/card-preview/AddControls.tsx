import { AlertTriangle, Check, Clock, Loader2, Plus, Undo2, X } from 'lucide-react';
import type { CardType, VocabCardTemplates } from 'shared';
import type { MigrationInfo } from '@/lib/api/anki';
import { cn } from '@/lib/utils';
import { CardFooter } from '../ui/Card';
import { Button } from '../ui/Button';
import { Badge } from '../ui/Badge';

interface AddControlsProps {
  leftHanded: boolean;
  // Session status
  isAdded: boolean;
  isQueued: boolean;
  addedToDeck: string | null;
  addedNoteId: number | null;
  unverified: boolean;
  undoPending: boolean;
  onUndo: () => void;
  onRemoveFromQueue: () => void;
  // Add state machine (see useAddCard)
  confirmDuplicate: boolean;
  migrationInfo: MigrationInfo[] | null;
  addError: string | null;
  generatingMC: boolean;
  addPending: boolean;
  ankiConnected: boolean;
  selectedTypes: Set<CardType>;
  onToggleType: (type: CardType) => void;
  vocabTemplates: VocabCardTemplates;
  onToggleVocabTemplate: (key: keyof VocabCardTemplates) => void;
  onAdd: () => void;
  onApproveMigration: () => void;
  onDismissMigration: () => void;
  onSkip: () => void;
}

/** Footer row: add / queue / duplicate-confirm / migration-confirm / added states. */
export function AddControls({
  leftHanded,
  isAdded,
  isQueued,
  addedToDeck,
  addedNoteId,
  unverified,
  undoPending,
  onUndo,
  onRemoveFromQueue,
  confirmDuplicate,
  migrationInfo,
  addError,
  generatingMC,
  addPending,
  ankiConnected,
  selectedTypes,
  onToggleType,
  vocabTemplates,
  onToggleVocabTemplate,
  onAdd,
  onApproveMigration,
  onDismissMigration,
  onSkip,
}: AddControlsProps) {
  return (
    <CardFooter
      className={`pt-1.5 pb-2.5 sm:pt-2 sm:pb-3 px-3 sm:px-6 gap-2 flex-wrap ${leftHanded ? 'flex-row' : 'flex-row-reverse'} justify-end`}
    >
      {isAdded ? (
        <>
          {addedNoteId && (
            <Button
              variant="ghost"
              size="sm"
              onClick={onUndo}
              disabled={undoPending}
              className="h-6 text-xs"
            >
              {undoPending ? (
                <Loader2 className="h-3 w-3 animate-spin" />
              ) : (
                <>
                  <Undo2 className="h-3 w-3 mr-1" />
                  Undo
                </>
              )}
            </Button>
          )}
          <Badge
            variant="default"
            className={cn('mr-auto', unverified ? 'bg-amber-600' : 'bg-green-600')}
            title={unverified ? "Couldn't verify this card in Anki right now" : undefined}
          >
            {unverified ? (
              <AlertTriangle className="h-3 w-3 mr-1" />
            ) : (
              <Check className="h-3 w-3 mr-1" />
            )}
            Added to {addedToDeck}
            {unverified && <span className="sr-only"> (couldn&apos;t verify)</span>}
          </Badge>
        </>
      ) : isQueued ? (
        <>
          <Button variant="ghost" size="sm" onClick={onRemoveFromQueue} className="h-6 text-xs">
            <X className="h-3 w-3 mr-1" />
            Remove
          </Button>
          <Badge variant="default" className="bg-orange-600 mr-auto">
            <Clock className="h-3 w-3 mr-1" />
            Queued for {addedToDeck}
          </Badge>
        </>
      ) : confirmDuplicate ? (
        <>
          <Button onClick={onAdd} disabled={addPending} size="sm" variant="destructive">
            {addPending ? <Loader2 className="h-4 w-4 animate-spin" /> : 'Yes, add anyway'}
          </Button>
          <Button variant="outline" size="sm" onClick={onSkip}>
            No, skip
          </Button>
          <span className="text-sm text-yellow-600 dark:text-yellow-400 mr-auto">
            Add duplicate card?
          </span>
        </>
      ) : migrationInfo ? (
        <>
          <Button
            onClick={onApproveMigration}
            disabled={addPending}
            size="sm"
            variant="destructive"
          >
            {addPending ? <Loader2 className="h-4 w-4 animate-spin" /> : 'Yes, update note type'}
          </Button>
          <Button variant="outline" size="sm" onClick={onDismissMigration}>
            Cancel
          </Button>
          <div className="text-xs mr-auto space-y-1">
            {migrationInfo.map((m) => (
              <p key={m.modelName} className="text-yellow-600 dark:text-yellow-400">
                <span className="font-semibold">{m.modelName}</span> needs new fields:{' '}
                {m.newFields.join(', ')}
              </p>
            ))}
            <p className="text-muted-foreground">
              Adding fields forces a one-way sync in Anki — you&apos;ll need to choose Upload or
              Download next time you sync.
            </p>
          </div>
        </>
      ) : (
        <>
          <div className="flex flex-col gap-1 mr-auto text-xs">
            <div className="flex items-center gap-3">
              <label className="flex items-center gap-1 cursor-pointer">
                <input
                  type="checkbox"
                  checked={selectedTypes.has('vocab')}
                  onChange={() => onToggleType('vocab')}
                  className="h-3 w-3"
                />
                Vocab
              </label>
              <label className="flex items-center gap-1 cursor-pointer">
                <input
                  type="checkbox"
                  checked={selectedTypes.has('cloze')}
                  onChange={() => onToggleType('cloze')}
                  className="h-3 w-3"
                />
                Cloze
              </label>
              <label className="flex items-center gap-1 cursor-pointer">
                <input
                  type="checkbox"
                  checked={selectedTypes.has('mcCloze')}
                  onChange={() => onToggleType('mcCloze')}
                  className="h-3 w-3"
                />
                MC
                {generatingMC && <Loader2 className="h-3 w-3 animate-spin" />}
              </label>
            </div>
            {selectedTypes.has('vocab') && (
              <div className="flex items-center gap-3 pl-4 text-muted-foreground">
                <label className="flex items-center gap-1 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={vocabTemplates.recognition}
                    onChange={() => onToggleVocabTemplate('recognition')}
                    className="h-3 w-3"
                  />
                  Recognition
                </label>
                <label className="flex items-center gap-1 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={vocabTemplates.production}
                    onChange={() => onToggleVocabTemplate('production')}
                    className="h-3 w-3"
                  />
                  Production
                </label>
                <label className="flex items-center gap-1 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={vocabTemplates.listening}
                    onChange={() => onToggleVocabTemplate('listening')}
                    className="h-3 w-3"
                  />
                  Listening
                </label>
              </div>
            )}
          </div>
          <Button
            onClick={onAdd}
            disabled={addPending || generatingMC || selectedTypes.size === 0}
            size="sm"
          >
            {addPending || generatingMC ? (
              <>
                <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                Adding...
              </>
            ) : (
              <>
                <Plus className="h-4 w-4 mr-2" />
                {ankiConnected ? 'Add to Anki' : 'Queue for Anki'}
              </>
            )}
          </Button>
        </>
      )}
      {addError && (
        <p className="text-xs sm:text-sm text-red-600 dark:text-red-300 w-full">{addError}</p>
      )}
    </CardFooter>
  );
}
