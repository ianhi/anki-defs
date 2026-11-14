import { useState } from 'react';
import { DEFAULT_TEXT_MODEL, type CardPreview as CardPreviewType } from 'shared';
import { useSettingsStore } from '@/hooks/useSettings';
import { createLogger } from '@/lib/logger';
import { chatApi } from '@/lib/api/chat';
import { estimateCostLabel } from '@/lib/models';
import { useCardDestination } from '@/hooks/useCardDestination';

const log = createLogger('CardPreview');

/** Prompt and answer size of one `/chat/shorten` call (measured: ~1,230 in, ~45 out). */
const SHORTEN_TOKENS = { input: 1300, output: 60 };

/**
 * Inline word/definition edits, the sentence choice (shortened or original; shortened by
 * default), plus the "ask AI for the dictionary form" and "shorten (again)" actions.
 * Relemmatize and shorten are paid calls: each runs only from a click, and its button is
 * disabled while `isRelemmatizing` / `isShortening` is true.
 */
export function useCardEdits(preview: CardPreviewType) {
  const [editedWord, setEditedWord] = useState<string | null>(null);
  const [editedDefinition, setEditedDefinition] = useState<string | null>(null);
  const [isEditing, setIsEditing] = useState(false);
  const [isRelemmatizing, setIsRelemmatizing] = useState(false);
  const [useShortened, setUseShortened] = useState(true);
  const [remade, setRemade] = useState<{ sentence: string; translation: string } | null>(null);
  const [isShortening, setIsShortening] = useState(false);
  const [shortenError, setShortenError] = useState<string | null>(null);
  const { deck } = useCardDestination();
  const model = useSettingsStore((s) => s.settings.openRouterModel) || DEFAULT_TEXT_MODEL;

  const currentWord = editedWord ?? preview.word;
  const currentDefinition = editedDefinition ?? preview.definition;
  const shortSentence = remade?.sentence ?? preview.shortenedSentence ?? '';
  const shortTranslation = remade?.translation ?? preview.shortenedTranslation ?? '';
  const shortened = useShortened && !!shortSentence;
  const currentSentence = shortened ? shortSentence : preview.exampleSentence;
  const currentTranslation = shortened ? shortTranslation : preview.sentenceTranslation;
  const shortenCost = estimateCostLabel(model, SHORTEN_TOKENS.input, SHORTEN_TOKENS.output);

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

  const handleShorten = async (note?: string) => {
    setIsShortening(true);
    setShortenError(null);
    try {
      const result = await chatApi.shorten({
        sentence: preview.exampleSentence,
        word: currentWord,
        previous: shortSentence || undefined,
        note: note || undefined,
        deck,
      });
      setRemade({ sentence: result.shortenedSentence, translation: result.shortenedTranslation });
      setUseShortened(true);
    } catch (error) {
      log.error('Failed to shorten:', error);
      setShortenError(error instanceof Error ? error.message : 'Shortening failed');
    } finally {
      setIsShortening(false);
    }
  };

  return {
    currentWord,
    currentDefinition,
    shortened,
    setUseShortened,
    shortSentence,
    shortTranslation,
    currentSentence,
    currentTranslation,
    isShortening,
    shortenError,
    shortenCost,
    handleShorten,
    setEditedWord,
    setEditedDefinition,
    isEditing,
    setIsEditing,
    isRelemmatizing,
    handleRelemmatize,
  };
}
