import { useState, type ChangeEvent } from 'react';
import type { Settings } from 'shared';
import { DEFAULT_TEXT_MODEL, DEFAULT_VISION_MODEL, OPENROUTER_MODELS } from 'shared';
import { pricingFor } from '@/lib/models';
import { settingsApi } from '@/lib/api/settings';
import { useSettingsStore } from '@/hooks/useSettings';
import { newLanguageEntry, primaryLanguage } from '@/lib/languages';
import { useDecks, useLanguages } from '@/hooks/useAnki';
import { useQuery } from '@tanstack/react-query';
import { Button } from './ui/Button';
import { Input } from './ui/Input';
import { Select } from './ui/Select';
import { Label } from './ui/Label';
import { Loader2 } from 'lucide-react';
import { LanguageDropdown } from './LanguageDropdown';

function getDefaultModelLabel(): string {
  return OPENROUTER_MODELS.find((m) => m.value === DEFAULT_TEXT_MODEL)?.label ?? DEFAULT_TEXT_MODEL;
}

/** Estimate cost per 1000 cards for a model (based on ~680 tokens per card avg) */
function estimateCostPer1000(modelId: string): string | null {
  const pricing = pricingFor(modelId);
  if (!pricing) return null;
  if (pricing.input === 0 && pricing.output === 0) return 'Free';
  // Average observed: ~600 input + ~80 output tokens per card
  const costPerCard = (600 * pricing.input + 80 * pricing.output) / 1_000_000;
  const per1000 = costPerCard * 1000;
  if (per1000 < 0.01) return '<$0.01';
  return `~$${per1000.toFixed(2)}`;
}

interface OnboardingModalProps {
  onComplete: () => void;
}

export function OnboardingModal({ onComplete }: OnboardingModalProps) {
  const initialTargetLanguage = useSettingsStore((s) => primaryLanguage(s.settings));
  const deckLanguages = useSettingsStore((s) => s.settings.deckLanguages);
  const existingLanguages = useSettingsStore((s) => s.settings.languages);
  const ttsDefaultProvider = useSettingsStore((s) => s.settings.ttsDefaultProvider);
  const translationPrefix = useSettingsStore((s) => s.settings.translationPrefix);
  const initialVisionModel = useSettingsStore((s) => s.settings.openRouterVisionModel);
  const loadSettings = useSettingsStore((s) => s.loadSettings);
  const { data: decks } = useDecks();
  const { data: languages } = useLanguages();
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [apiKey, setApiKey] = useState('');
  const [model, setModel] = useState('');
  const [deck, setDeck] = useState('');
  const [deckLanguage, setDeckLanguageInput] = useState(initialTargetLanguage);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const { data: serverSettings } = useQuery({
    queryKey: ['settings'],
    queryFn: settingsApi.get,
  });

  const keyringAvailable =
    serverSettings && '_keyringAvailable' in serverSettings
      ? (serverSettings._keyringAvailable as boolean)
      : true;

  const effectiveModel = model || DEFAULT_TEXT_MODEL;
  const costEstimate = estimateCostPer1000(effectiveModel);

  const handleNext = () => {
    if (step === 1) {
      if (!apiKey.trim()) {
        setError('An API key is required to generate flashcards.');
        return;
      }
      setError('');
      setStep(2);
    } else if (step === 2) {
      setStep(3);
    }
  };

  const buildUpdates = (withConsent = false) => {
    const updates: Partial<Settings> & { _insecureStorageConsent?: boolean } = {
      openRouterApiKey: apiKey,
      activeLanguage: deckLanguage,
      // The language chosen for the deck (added if not listed yet), with the deck as its Chat deck.
      languages: (existingLanguages.some((l) => l.code === deckLanguage)
        ? existingLanguages
        : [...existingLanguages, newLanguageEntry(deckLanguage, ttsDefaultProvider)]
      ).map((l) => (l.code === deckLanguage && deck ? { ...l, chatDeck: deck } : l)),
      deckLanguages: deck ? { ...deckLanguages, [deck]: deckLanguage } : deckLanguages,
    };

    if (withConsent) updates._insecureStorageConsent = true;

    if (model) updates.openRouterModel = model;
    // Photo import needs a vision-capable model; fall back to the registry default.
    if (!initialVisionModel) updates.openRouterVisionModel = DEFAULT_VISION_MODEL;

    return updates;
  };

  const handleFinish = async () => {
    setSaving(true);
    setError('');

    try {
      const updates = { ...buildUpdates(!keyringAvailable), onboardingComplete: true };
      const saved = await settingsApi.update(updates);
      loadSettings(saved);
      onComplete();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save settings');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[70] flex items-center justify-center bg-black/60 p-4">
      <div className="bg-card rounded-lg shadow-xl w-full max-w-lg sm:max-w-2xl border border-border flex flex-col max-h-[90vh]">
        <div className="px-6 pt-6 pb-2">
          <h2 className="text-xl font-semibold">
            {step === 1 ? 'Welcome' : step === 2 ? 'Choose a deck' : 'How it works'}
          </h2>
          <p className="text-sm text-muted-foreground mt-1">
            {step === 1 &&
              'This app uses AI to generate Anki flashcards from vocabulary words and sentences. Connect OpenRouter to get started.'}
            {step === 2 && 'Pick the Anki deck where cards made in Chat will be added.'}
            {step === 3 && 'A few tips to get the most out of the app.'}
          </p>
        </div>

        <div className="px-6 py-4 space-y-4 flex-1 overflow-y-auto">
          {step === 1 && (
            <>
              <div className="text-xs text-muted-foreground space-y-1 p-3 bg-muted/50 rounded">
                <p>
                  OpenRouter aggregates multiple AI providers (Gemini, Gemma, DeepSeek, Claude,
                  ...). Some models are free, others are pay-per-use. Data policies vary by
                  provider.
                  {costEstimate && costEstimate !== 'Free' && (
                    <> Estimated cost with default model: {costEstimate} per 1,000 cards.</>
                  )}
                </p>
              </div>

              <div className="space-y-2">
                <Label htmlFor="ob-key">API Key</Label>
                <Input
                  id="ob-key"
                  type="password"
                  value={apiKey}
                  onChange={(e: ChangeEvent<HTMLInputElement>) => setApiKey(e.target.value)}
                  placeholder="sk-or-..."
                />
                <p className="text-xs text-muted-foreground">
                  Get a key at{' '}
                  <a
                    href="https://openrouter.ai/keys"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="underline hover:text-foreground"
                  >
                    OpenRouter
                  </a>
                </p>
                {!keyringAvailable && (
                  <div className="p-2 rounded border border-yellow-500/50 bg-yellow-50 dark:bg-yellow-950">
                    <p className="text-xs text-yellow-800 dark:text-yellow-200">
                      <strong>Key storage:</strong> No system keyring detected — key will be saved
                      in a local config file (readable only by your OS user).
                    </p>
                  </div>
                )}
              </div>

              <div className="space-y-2">
                <Label htmlFor="ob-model">Model</Label>
                <Select
                  id="ob-model"
                  value={model}
                  onChange={(e: ChangeEvent<HTMLSelectElement>) => setModel(e.target.value)}
                >
                  <option value="">Default ({getDefaultModelLabel()})</option>
                  {OPENROUTER_MODELS.map((m) => {
                    const cost = estimateCostPer1000(m.value);
                    return (
                      <option key={m.value} value={m.value}>
                        {m.label}
                        {cost ? ` (${cost}/1K cards)` : ''}
                      </option>
                    );
                  })}
                </Select>
              </div>
            </>
          )}

          {step === 2 && (
            <div className="space-y-4">
              <div className="space-y-2">
                <Label htmlFor="ob-deck">Chat deck</Label>
                <Select
                  id="ob-deck"
                  value={deck}
                  onChange={(e: ChangeEvent<HTMLSelectElement>) => setDeck(e.target.value)}
                  disabled={!decks || decks.length === 0}
                >
                  <option value="">Select deck...</option>
                  {decks?.map((d) => (
                    <option key={d} value={d}>
                      {d}
                    </option>
                  )) ?? <option>No decks available</option>}
                </Select>
                <p className="text-xs text-muted-foreground">
                  Each language has a Chat deck and a Reader deck; change them anytime in Settings.
                </p>
              </div>
              <div className="space-y-2">
                <Label htmlFor="ob-lang">Language for this deck</Label>
                <LanguageDropdown
                  id="ob-lang"
                  value={deckLanguage}
                  languages={languages}
                  customLanguages={existingLanguages}
                  onChange={setDeckLanguageInput}
                />
                <p className="text-xs text-muted-foreground">
                  Cards created in this deck will be generated in this language.
                </p>
              </div>
            </div>
          )}

          {step === 3 && (
            <div className="space-y-4 text-sm text-muted-foreground">
              <div>
                <p className="font-medium text-foreground">Type in your target language</p>
                <p>
                  Enter a word or paste a sentence. The AI generates flashcards with definitions,
                  examples, and translations.
                </p>
              </div>
              <div>
                <p className="font-medium text-foreground">Or type in English</p>
                <p>
                  English input is auto-detected and generates cards in your target language. You
                  can also prefix with{' '}
                  <code className="bg-muted px-1 rounded">{translationPrefix}</code> to force it.
                </p>
              </div>
              <div>
                <p className="font-medium text-foreground">Highlight words in sentences</p>
                <p>When you paste a sentence, select which words you want cards for:</p>
                <ul className="list-disc list-inside ml-1 mt-1 space-y-0.5">
                  <li>Tap words in the Focus bar above the input (mobile)</li>
                  <li>
                    <kbd className="bg-muted px-1 py-0.5 rounded border border-border text-xs">
                      Ctrl+B
                    </kbd>{' '}
                    /{' '}
                    <kbd className="bg-muted px-1 py-0.5 rounded border border-border text-xs">
                      Cmd+B
                    </kbd>{' '}
                    to bold-select words (desktop)
                  </li>
                  <li>
                    Or wrap manually: <code className="bg-muted px-1 rounded">**word**</code>
                  </li>
                </ul>
              </div>
            </div>
          )}

          {error && <p className="text-sm text-destructive">{error}</p>}
        </div>

        <div className="px-6 pb-6 flex justify-between">
          <div>
            {step > 1 && (
              <Button variant="outline" onClick={() => setStep((step - 1) as 1 | 2)}>
                Back
              </Button>
            )}
          </div>
          {step < 3 ? (
            <Button onClick={handleNext}>Next</Button>
          ) : (
            <Button onClick={handleFinish} disabled={saving}>
              {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : 'Start'}
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
