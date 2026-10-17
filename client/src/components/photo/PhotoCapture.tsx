import { useState, useRef, useCallback, useEffect } from 'react';
import type { CardPreview as CardPreviewType, ClozeItem, VocabPair, TokenUsage } from 'shared';
import { CONFIRM_ABOVE_CALLS, DEFAULT_VISION_MODEL, assertNever } from 'shared';
import { Button } from '../ui/Button';
import { useLeaveWarning } from '@/lib/leaveGuard';
import { photoApi } from '@/lib/api/photo';
import { confirmBulkAdd, isBreakerTrip } from '@/lib/bulkAdd';
import { parseTags } from '@/lib/utils';
import { useSettingsStore } from '@/hooks/useSettings';
import { useCreateNote } from '@/hooks/useAnki';
import { useSessionCards } from '@/hooks/useSessionCards';
import { UploadStep } from './UploadStep';
import { ExtractStep } from './ExtractStep';
import { GenerateStep } from './GenerateStep';
import { ClozeTranscribeStep } from './ClozeTranscribeStep';
import { ClozeReviewStep } from './ClozeReviewStep';

/** `vocab`: a word list. `cloze`: textbook exercises. The Bulk home's tile picks it. */
export type PhotoMode = 'vocab' | 'cloze';
type Step = 'upload' | 'extract' | 'generate' | 'cloze-transcribe' | 'cloze-review';

export function PhotoCapture({ mode, onBack }: { mode: PhotoMode; onBack: () => void }) {
  const [step, setStep] = useState<Step>('upload');
  const [imageUrl, setImageUrl] = useState<string | null>(null);
  const [imageBlob, setImageBlob] = useState<Blob | null>(null);
  const [cardPreviews, setCardPreviews] = useState<CardPreviewType[]>([]);
  const [isExtracting, setIsExtracting] = useState(false);
  const [isGenerating, setIsGenerating] = useState(false);
  const [hasExtracted, setHasExtracted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [extraTag, setExtraTag] = useState('');
  const [extractUsage, setExtractUsage] = useState<TokenUsage | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const [addingAll, setAddingAll] = useState(false);
  const [addAllResult, setAddAllResult] = useState<{ added: number } | null>(null);
  const [selectedCount, setSelectedCount] = useState(0);
  const defaultDeck = useSettingsStore((s) => s.settings.defaultDeck);
  const visionModel = useSettingsStore((s) => s.settings.openRouterVisionModel);
  const createNote = useCreateNote();
  const { addCard, addToPendingQueue } = useSessionCards();

  // Cloze-specific state
  const [clozeItems, setClozeItems] = useState<ClozeItem[]>([]);
  const [clozeUnsupported, setClozeUnsupported] = useState<string[]>([]);

  // Paid work that leaving would drop: a running call, extracted pairs, previews not yet
  // added, or the exercise flow (its results live in child steps).
  const unsavedPreviews = step === 'generate' && cardPreviews.length > 0 && !addAllResult;
  const hasUnsavedWork =
    isExtracting ||
    isGenerating ||
    unsavedPreviews ||
    (step === 'extract' && hasExtracted) ||
    step === 'cloze-transcribe' ||
    step === 'cloze-review';
  useLeaveWarning(
    hasUnsavedWork
      ? 'Leaving now discards this photo and any extracted or generated cards that are not yet added to Anki. Leave anyway?'
      : null
  );

  const [examples, setExamples] = useState<string[]>([]);
  const isDev = import.meta.env.DEV;

  useEffect(() => {
    if (isDev) {
      photoApi.listExamples().then((r) => setExamples(r.examples));
    }
    return () => {
      abortRef.current?.abort();
    };
  }, [isDev]);

  const setImage = useCallback(
    (blob: Blob) => {
      if (imageUrl) URL.revokeObjectURL(imageUrl);
      setImageBlob(blob);
      setImageUrl(URL.createObjectURL(blob));
      setStep(mode === 'cloze' ? 'cloze-transcribe' : 'extract');
      setError(null);
    },
    [imageUrl, mode]
  );

  const loadExample = useCallback(
    async (filename: string) => {
      try {
        const result = await photoApi.getExample(filename);
        const binary = atob(result.imageBase64);
        const bytes = new Uint8Array(binary.length);
        for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
        setImage(new Blob([bytes], { type: result.mimeType }));
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to load example');
      }
    },
    [setImage]
  );

  const handleExtract = useCallback(
    async (blob: Blob, instructions: string): Promise<VocabPair[]> => {
      setIsExtracting(true);
      setError(null);
      try {
        const result = await photoApi.extract(blob, defaultDeck, instructions);
        if (result.usage) {
          setExtractUsage((prev) =>
            prev
              ? {
                  ...prev,
                  inputTokens: prev.inputTokens + result.usage!.inputTokens,
                  outputTokens: prev.outputTokens + result.usage!.outputTokens,
                }
              : result.usage!
          );
        }
        if (result.pairs.length > 0) setHasExtracted(true);
        return result.pairs;
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to extract vocab from image');
        return [];
      } finally {
        setIsExtracting(false);
      }
    },
    [defaultDeck]
  );

  const handleGenerate = useCallback(
    async (pairs: VocabPair[]) => {
      if (pairs.length === 0) return;

      // Estimate-and-confirm: the server counts the AI calls without making any, and
      // refuses the real request unless it carries that count back as `confirmedCalls`.
      let confirmedCalls: number;
      try {
        const { plannedCalls } = await photoApi.estimateGenerate(pairs, defaultDeck);
        confirmedCalls = plannedCalls;
        if (
          plannedCalls > CONFIRM_ABOVE_CALLS &&
          !window.confirm(
            `Generating these cards will make about ${plannedCalls} AI calls. Continue?`
          )
        ) {
          return;
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Could not estimate the AI calls needed');
        return;
      }

      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      setIsGenerating(true);
      setCardPreviews([]);
      setError(null);
      setStep('generate');
      setSelectedCount(pairs.length);

      try {
        for await (const event of photoApi.generate(
          pairs,
          defaultDeck,
          controller.signal,
          confirmedCalls
        )) {
          switch (event.type) {
            case 'card_preview':
              setCardPreviews((prev) => [...prev, event.data]);
              break;
            case 'usage':
            case 'done':
              break;
            case 'error':
              setError(event.data);
              break;
            case 'circuit_open':
              setError(event.data.message);
              break;
            default:
              assertNever(event);
          }
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        setError(err instanceof Error ? err.message : 'Generation failed');
      } finally {
        setIsGenerating(false);
      }
    },
    [defaultDeck]
  );

  const handleAddAll = useCallback(async () => {
    const nonDuplicates = cardPreviews.filter((p) => !p.alreadyExists);
    if (nonDuplicates.length === 0) return;

    if (addingAll) return;
    const { settings, resolveActiveLanguage } = useSettingsStore.getState();
    if (
      !confirmBulkAdd(
        nonDuplicates.map(() => ({ deck: defaultDeck, cardType: 'vocab' as const })),
        settings,
        resolveActiveLanguage
      )
    ) {
      return;
    }

    setAddingAll(true);
    setAddAllResult(null);
    let added = 0;

    for (const preview of nonDuplicates) {
      try {
        const result = await createNote.mutateAsync({
          deck: defaultDeck,
          cardType: 'vocab',
          word: preview.word,
          definition: preview.definition,
          nativeDefinition: preview.nativeDefinition,
          example: preview.exampleSentence,
          translation: preview.sentenceTranslation,
          tags: ['auto-generated', ...parseTags(extraTag)],
        });
        addCard(preview, defaultDeck, result.modelName, result.noteId);
        added++;
      } catch (err) {
        // Breaker tripped: stop spending; the remaining previews stay un-added.
        if (isBreakerTrip(err)) break;
        addToPendingQueue(preview, defaultDeck, '');
        added++;
      }
    }

    setAddingAll(false);
    setAddAllResult({ added });
  }, [addingAll, cardPreviews, defaultDeck, createNote, addCard, addToPendingQueue, extraTag]);

  const handleReset = useCallback(() => {
    abortRef.current?.abort();
    if (imageUrl) URL.revokeObjectURL(imageUrl);
    setStep('upload');
    setImageUrl(null);
    setImageBlob(null);
    setCardPreviews([]);
    setError(null);
    setExtractUsage(null);
    setExtraTag('');
    setHasExtracted(false);
    setAddAllResult(null);
    setClozeItems([]);
    setClozeUnsupported([]);
  }, [imageUrl]);

  return (
    <div className="flex-1 flex flex-col overflow-hidden">
      {/* Header */}
      <div className="flex items-center gap-2 px-3 py-2 border-b border-border flex-shrink-0">
        <h2 className="font-medium text-sm">
          {mode === 'cloze' ? 'Exercise photo' : 'Word list photo'}
        </h2>

        {step !== 'upload' && (
          <Button variant="ghost" size="sm" onClick={handleReset} className="ml-auto text-xs">
            Start over
          </Button>
        )}
      </div>

      {/* Content */}
      <div className="flex-1 overflow-y-auto">
        {error && (
          <div className="mx-4 mt-3 p-3 rounded-md bg-destructive/10 text-destructive text-sm">
            {error}
          </div>
        )}

        {step === 'upload' && (
          <UploadStep
            onImage={setImage}
            onError={setError}
            isDev={isDev}
            examples={examples}
            onLoadExample={loadExample}
          />
        )}

        {step === 'extract' && imageUrl && imageBlob && (
          <ExtractStep
            imageUrl={imageUrl}
            imageBlob={imageBlob}
            model={visionModel || DEFAULT_VISION_MODEL}
            extractUsage={extractUsage}
            onExtract={handleExtract}
            onGenerate={handleGenerate}
            isExtracting={isExtracting}
            extraTag={extraTag}
            onExtraTagChange={setExtraTag}
          />
        )}

        {step === 'generate' && (
          <GenerateStep
            cardPreviews={cardPreviews}
            selectedCount={selectedCount}
            isGenerating={isGenerating}
            extraTag={extraTag}
            onAddAll={handleAddAll}
            addingAll={addingAll}
            addAllResult={addAllResult}
            onReset={handleReset}
            onGoBack={() => setStep('extract')}
          />
        )}

        {step === 'cloze-transcribe' && imageUrl && imageBlob && (
          <ClozeTranscribeStep
            imageUrl={imageUrl}
            imageBlob={imageBlob}
            onExtracted={(items, unsupported) => {
              setClozeItems(items);
              setClozeUnsupported(unsupported);
              setStep('cloze-review');
            }}
          />
        )}

        {step === 'cloze-review' && (
          <ClozeReviewStep
            items={clozeItems}
            unsupported={clozeUnsupported}
            extraTag={extraTag}
            onExtraTagChange={setExtraTag}
            onReset={handleReset}
            onGoBack={() => setStep('cloze-transcribe')}
          />
        )}
      </div>

      <div className="border-t border-border px-3 py-2 flex-shrink-0">
        <Button variant="ghost" size="sm" onClick={onBack}>
          Back
        </Button>
      </div>
    </div>
  );
}
