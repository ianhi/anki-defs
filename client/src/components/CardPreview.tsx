import { useState } from 'react';
import type { CardPreview as CardPreviewType } from 'shared';
import { Card } from './ui/Card';
import { useSettingsStore } from '@/hooks/useSettings';
import { AddControls } from './card-preview/AddControls';
import { CardBody } from './card-preview/CardBody';
import { CardTitleRow } from './card-preview/CardTitleRow';
import { RetryWithContext } from './card-preview/RetryWithContext';
import { useAddCard } from './card-preview/useAddCard';
import { useCardEdits } from './card-preview/useCardEdits';
import { useSessionStatus } from './card-preview/useSessionStatus';
import { useCardDestination } from '@/hooks/useCardDestination';

interface CardPreviewProps {
  preview: CardPreviewType;
  isDismissed?: boolean;
  onDismiss?: () => void;
  assistantMsgId?: string;
  onRetryWithContext?: (assistantMsgId: string, context: string) => void;
  extraTags?: string[];
  /** Called once the card is added (or queued while Anki is unreachable). */
  onAdded?: () => void;
}

/** Composer for one card preview; the pieces live in `card-preview/`. */
export function CardPreview({
  preview,
  isDismissed,
  onDismiss,
  assistantMsgId,
  onRetryWithContext,
  extraTags,
  onAdded,
}: CardPreviewProps) {
  const session = useSessionStatus(preview.word);
  const edits = useCardEdits(preview);
  const [showExisting, setShowExisting] = useState(true);

  const leftHanded = useSettingsStore((s) => s.settings.leftHanded);
  const { language: cardLanguage } = useCardDestination();

  const { currentWord, currentDefinition, currentSentence, currentTranslation } = edits;

  // Check if word exists in session cards (in addition to Anki check from server)
  const existsInSession = session.sessionCards.hasWord(currentWord);
  const alreadyExists = preview.alreadyExists || existsInSession;

  const add = useAddCard({
    preview,
    currentWord,
    currentDefinition,
    currentSentence,
    currentTranslation,
    alreadyExists,
    extraTags,
    addCard: session.sessionCards.addCard,
    addToPendingQueue: session.sessionCards.addToPendingQueue,
    onAdded,
  });

  // The note's first audio text fixes its voice: the word for a vocab note, else the cloze sentence.
  const audioSeed =
    add.selectedTypes.has('vocab') || !currentSentence ? currentWord : currentSentence;

  if (isDismissed) return null;

  const handleDismiss = () => {
    onDismiss?.();
  };

  const canModify = !session.isAdded && !session.isQueued;

  return (
    <Card
      className={`bg-background ${alreadyExists ? 'border-yellow-500/50' : 'border-primary/20'}`}
    >
      <CardTitleRow
        preview={preview}
        currentWord={currentWord}
        currentDefinition={currentDefinition}
        cardLanguage={cardLanguage}
        audioSeed={audioSeed}
        isEditing={edits.isEditing}
        isRelemmatizing={edits.isRelemmatizing}
        canModify={canModify}
        onEditWord={edits.setEditedWord}
        onEditDefinition={edits.setEditedDefinition}
        onSetEditing={edits.setIsEditing}
        onRelemmatize={edits.handleRelemmatize}
        onDismiss={handleDismiss}
      />
      <CardBody
        preview={preview}
        alreadyExists={alreadyExists}
        showExisting={showExisting}
        onToggleExisting={() => setShowExisting(!showExisting)}
        cardLanguage={cardLanguage}
        audioSeed={audioSeed}
        shortened={edits.shortened}
        onChooseShortened={canModify ? edits.setUseShortened : undefined}
        shorten={{
          sentence: edits.shortSentence,
          translation: edits.shortTranslation,
          isShortening: edits.isShortening,
          error: edits.shortenError,
          cost: edits.shortenCost,
          onShorten: canModify ? (note) => void edits.handleShorten(note) : undefined,
        }}
      />
      <AddControls
        leftHanded={leftHanded}
        isAdded={session.isAdded}
        isQueued={session.isQueued}
        addedToDeck={session.addedToDeck}
        addedNoteId={session.addedNoteId}
        unverified={session.unverified}
        undoPending={session.undoPending}
        onUndo={session.handleUndo}
        onRemoveFromQueue={session.handleRemoveFromQueue}
        confirmDuplicate={add.confirmDuplicate}
        migrationInfo={add.migrationInfo}
        addError={add.addError}
        generatingMC={add.generatingMC}
        addPending={add.addPending}
        ankiConnected={add.ankiConnected}
        selectedTypes={add.selectedTypes}
        onToggleType={add.toggleType}
        vocabTemplates={add.vocabTemplates}
        onToggleVocabTemplate={add.toggleVocabTemplate}
        onAdd={() => add.handleAddCard()}
        onApproveMigration={add.handleApproveMigration}
        onDismissMigration={add.dismissMigration}
        onSkip={handleDismiss}
      />
      {canModify && onRetryWithContext && assistantMsgId && (
        <RetryWithContext onSubmit={(context) => onRetryWithContext(assistantMsgId, context)} />
      )}
    </Card>
  );
}
