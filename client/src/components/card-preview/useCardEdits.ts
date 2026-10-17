import { useState } from 'react';
import type { CardPreview as CardPreviewType } from 'shared';
import { createLogger } from '@/lib/logger';
import { chatApi } from '@/lib/api/chat';

const log = createLogger('CardPreview');

/**
 * Inline word/definition edits plus the "ask AI for the dictionary form" action.
 * Relemmatize is a paid call: it runs only from a click, and the button is disabled while
 * `isRelemmatizing` is true.
 */
export function useCardEdits(preview: CardPreviewType) {
  const [editedWord, setEditedWord] = useState<string | null>(null);
  const [editedDefinition, setEditedDefinition] = useState<string | null>(null);
  const [isEditing, setIsEditing] = useState(false);
  const [isRelemmatizing, setIsRelemmatizing] = useState(false);

  const currentWord = editedWord ?? preview.word;
  const currentDefinition = editedDefinition ?? preview.definition;

  const handleRelemmatize = async () => {
    setIsRelemmatizing(true);
    try {
      const result = await chatApi.relemmatize({
        word: currentWord,
        sentence: preview.exampleSentence || undefined,
      });
      setEditedWord(result.lemma);
      if (result.definition) {
        setEditedDefinition(result.definition);
      }
      setIsEditing(false);
    } catch (error) {
      log.error('Failed to relemmatize:', error);
    } finally {
      setIsRelemmatizing(false);
    }
  };

  return {
    currentWord,
    currentDefinition,
    setEditedWord,
    setEditedDefinition,
    isEditing,
    setIsEditing,
    isRelemmatizing,
    handleRelemmatize,
  };
}
