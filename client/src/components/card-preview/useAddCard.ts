import { useState } from 'react';
import type {
  CardContent,
  CardPreview as CardPreviewType,
  CardType,
  VocabCardTemplates,
} from 'shared';
import { useCreateNote, useAnkiStatus } from '@/hooks/useAnki';
import { MigrationRequiredError } from '@/lib/api/anki';
import type { MigrationInfo } from '@/lib/api/anki';
import { useSettingsStore } from '@/hooks/useSettings';
import { useCardDestination } from '@/hooks/useCardDestination';
import { noteTags } from '@/lib/cardDestination';

interface UseAddCardArgs {
  preview: CardPreviewType;
  currentWord: string;
  currentDefinition: string;
  /** The sentence going on the card (shortened or original) and its translation. */
  currentSentence: string;
  currentTranslation: string;
  alreadyExists: boolean;
  extraTags?: string[];
  addCard: (card: CardContent, deckName: string, modelName: string, noteId: number) => void;
  addToPendingQueue: (card: CardContent, deckName: string, modelName: string) => string;
  /** Called once the card is added, or queued for when Anki is reachable. */
  onAdded?: () => void;
}

/**
 * The add-to-Anki state machine: card-type selection, duplicate confirmation, note-type
 * migration approval, error display, and the add call itself (queues the card when Anki is
 * unreachable). Adding is click-only; the MC cloze note triggers one server-side AI call for
 * distractors, so `generatingMC` / `addPending` must keep the add buttons disabled.
 */
export function useAddCard({
  preview,
  currentWord,
  currentDefinition,
  currentSentence,
  currentTranslation,
  alreadyExists,
  extraTags,
  addCard,
  addToPendingQueue,
  onAdded,
}: UseAddCardArgs) {
  const [confirmDuplicate, setConfirmDuplicate] = useState(false);
  const [migrationInfo, setMigrationInfo] = useState<MigrationInfo[] | null>(null);
  const [addError, setAddError] = useState<string | null>(null);
  const [generatingMC, setGeneratingMC] = useState(false);

  const destination = useCardDestination();
  const defaultCardTypes = useSettingsStore((s) => s.settings.defaultCardTypes);
  const settingsVocabCardTemplates = useSettingsStore((s) => s.settings.vocabCardTemplates);
  const [selectedTypes, setSelectedTypes] = useState<Set<CardType>>(
    () => new Set(defaultCardTypes)
  );
  // Per-card override of vocab template gates (defaults from settings).
  const [vocabTemplates, setVocabTemplates] = useState<VocabCardTemplates>(() => ({
    ...settingsVocabCardTemplates,
  }));

  const toggleType = (type: CardType) => {
    setSelectedTypes((prev) => {
      const next = new Set(prev);
      if (next.has(type)) next.delete(type);
      else next.add(type);
      return next;
    });
  };

  const toggleVocabTemplate = (key: keyof VocabCardTemplates) => {
    setVocabTemplates((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const { data: ankiConnected } = useAnkiStatus();
  const createNote = useCreateNote();

  const handleAddCard = async (approveMigration = false) => {
    // A duplicate with nothing to compare (added earlier this session) asks first; with the
    // Anki card shown above, the "Add as another meaning" tap is the confirmation.
    if (alreadyExists && !preview.existingCard && !confirmDuplicate) {
      setConfirmDuplicate(true);
      return;
    }

    const targetDeck = destination.deck;
    const cardPreview = {
      ...preview,
      word: currentWord,
      definition: currentDefinition,
      exampleSentence: currentSentence,
      sentenceTranslation: currentTranslation,
    };

    // If Anki is not connected, add to pending queue (model name unknown until server runs)
    if (!ankiConnected) {
      addToPendingQueue(cardPreview, targetDeck, '');
      return;
    }

    if (addError) setAddError(null);

    try {
      let firstNoteId: number | undefined;
      let firstModelName: string | undefined;

      // Vocab card
      if (selectedTypes.has('vocab')) {
        const result = await createNote.mutateAsync({
          deck: targetDeck,
          cardType: 'vocab',
          word: currentWord,
          definition: currentDefinition,
          nativeDefinition: preview.nativeDefinition,
          example: currentSentence,
          translation: currentTranslation,
          vocabTemplates,
          tags: noteTags(destination.tags, extraTags),
          ...(approveMigration && { approveMigration: true }),
        });
        firstNoteId = result.noteId;
        firstModelName = result.modelName;
      }

      // Basic cloze card
      if (selectedTypes.has('cloze')) {
        const result = await createNote.mutateAsync({
          deck: targetDeck,
          cardType: 'cloze',
          word: currentWord,
          definition: currentDefinition,
          nativeDefinition: preview.nativeDefinition,
          example: currentSentence,
          translation: currentTranslation,
          tags: noteTags(destination.tags, extraTags),
          ...(approveMigration && { approveMigration: true }),
        });
        if (!firstNoteId) {
          firstNoteId = result.noteId;
          firstModelName = result.modelName;
        }
      }

      // MC cloze card: the server makes one AI call for the distractors while creating it
      if (selectedTypes.has('mcCloze')) {
        setGeneratingMC(true);
        try {
          const result = await createNote.mutateAsync({
            deck: targetDeck,
            cardType: 'mcCloze',
            word: currentWord,
            definition: currentDefinition,
            nativeDefinition: preview.nativeDefinition,
            example: currentSentence,
            translation: currentTranslation,
            tags: noteTags(destination.tags, extraTags),
            ...(approveMigration && { approveMigration: true }),
          });
          if (!firstNoteId) {
            firstNoteId = result.noteId;
            firstModelName = result.modelName;
          }
        } finally {
          setGeneratingMC(false);
        }
      }

      if (firstNoteId) {
        addCard(cardPreview, targetDeck, firstModelName ?? '', firstNoteId);
        onAdded?.();
      }
    } catch (error) {
      if (error instanceof MigrationRequiredError) {
        setMigrationInfo(error.migrations);
        return;
      }
      const message = error instanceof Error ? error.message : 'Unknown error';
      if (
        !ankiConnected ||
        message.includes('Could not connect') ||
        message.includes('Request failed')
      ) {
        addToPendingQueue(cardPreview, targetDeck, '');
        onAdded?.();
      } else {
        setAddError(message);
      }
    }
  };

  const handleApproveMigration = () => {
    setMigrationInfo(null);
    handleAddCard(true);
  };

  return {
    selectedTypes,
    toggleType,
    vocabTemplates,
    toggleVocabTemplate,
    confirmDuplicate,
    migrationInfo,
    dismissMigration: () => setMigrationInfo(null),
    addError,
    generatingMC,
    addPending: createNote.isPending,
    ankiConnected: !!ankiConnected,
    handleAddCard,
    handleApproveMigration,
  };
}
