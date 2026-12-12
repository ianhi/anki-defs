import { useState } from 'react';
import type { ChangeEvent } from 'react';
import { STORY_KNOWN_PCT_MAX, STORY_KNOWN_PCT_MIN, STORY_LEVELS } from 'shared';
import type { Settings as SettingsType, StoryLevel } from 'shared';
import { usePlatform } from '@/hooks/useAnki';
import { openAndroidSpeechSettings } from '@/lib/androidHost';
import { hasTTS, hasVoicePicker } from '@/lib/tts';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { Label } from '../ui/Label';
import { Select } from '../ui/Select';
import { ApiTokenSection } from '../ApiTokenSection';
import { BrowserVoicePicker } from './BrowserVoicePicker';
import { ThemeSelector } from './ThemeSelector';
import type { SettingsTabProps } from './types';

export function PreferencesTab({ draft: localSettings, update }: SettingsTabProps) {
  const handleChange = <K extends keyof SettingsType>(key: K, value: SettingsType[K]) =>
    update({ [key]: value } as Partial<SettingsType>);
  const platform = usePlatform();
  // Typed text, so a half-typed "9" on the way to "95" is not clamped mid-edit.
  const [storyPctText, setStoryPctText] = useState(String(localSettings.storyTargetKnownPct));

  return (
    <>
      <ThemeSelector />

      <div className="flex items-center justify-between">
        <Label htmlFor="transliteration">Show transliteration</Label>
        <input
          id="transliteration"
          type="checkbox"
          checked={localSettings.showTransliteration}
          onChange={(e: ChangeEvent<HTMLInputElement>) =>
            handleChange('showTransliteration', e.target.checked)
          }
          className="h-4 w-4 rounded border-input"
        />
      </div>

      <div className="flex items-center justify-between">
        <Label htmlFor="left-handed">Left-handed mode</Label>
        <input
          id="left-handed"
          type="checkbox"
          checked={localSettings.leftHanded}
          onChange={(e: ChangeEvent<HTMLInputElement>) =>
            handleChange('leftHanded', e.target.checked)
          }
          className="h-4 w-4 rounded border-input"
        />
      </div>

      <div className="flex items-center justify-between">
        <Label htmlFor="auto-detect-english">Auto-detect English input</Label>
        <input
          id="auto-detect-english"
          type="checkbox"
          checked={localSettings.autoDetectEnglish}
          onChange={(e: ChangeEvent<HTMLInputElement>) =>
            handleChange('autoDetectEnglish', e.target.checked)
          }
          className="h-4 w-4 rounded border-input"
        />
      </div>

      <div className="flex items-start justify-between gap-3">
        <div className="space-y-0.5">
          <Label htmlFor="ai-deck-lemmatization">AI-lemmatize deck (comprehensibility)</Label>
          <p className="text-xs text-muted-foreground">
            Off: matches passage words against your deck as-is. On: spends AI to lemmatize deck
            headwords once — only helps decks that store inflected forms. Leave off if your cards
            already use dictionary forms.
          </p>
        </div>
        <input
          id="ai-deck-lemmatization"
          type="checkbox"
          checked={localSettings.aiDeckLemmatization}
          onChange={(e: ChangeEvent<HTMLInputElement>) =>
            handleChange('aiDeckLemmatization', e.target.checked)
          }
          className="mt-1 h-4 w-4 shrink-0 rounded border-input"
        />
      </div>

      <div className="flex items-start justify-between gap-3">
        <div className="space-y-0.5">
          <Label htmlFor="story-target-pct">Story comprehension target (%)</Label>
          <p className="text-xs text-muted-foreground">
            Share of a generated story&apos;s words you should already know ({STORY_KNOWN_PCT_MIN}–
            {STORY_KNOWN_PCT_MAX}). Used as the default in the Reader&apos;s story panel.
          </p>
        </div>
        <Input
          id="story-target-pct"
          type="number"
          inputMode="numeric"
          min={STORY_KNOWN_PCT_MIN}
          max={STORY_KNOWN_PCT_MAX}
          value={storyPctText}
          onChange={(e: ChangeEvent<HTMLInputElement>) => {
            setStoryPctText(e.target.value);
            const n = Number(e.target.value);
            if (Number.isInteger(n) && n >= STORY_KNOWN_PCT_MIN && n <= STORY_KNOWN_PCT_MAX) {
              handleChange('storyTargetKnownPct', n);
            }
          }}
          onBlur={() => setStoryPctText(String(localSettings.storyTargetKnownPct))}
          className="w-20 shrink-0"
        />
      </div>

      <div className="flex items-center justify-between gap-4">
        <div className="space-y-0.5">
          <Label htmlFor="story-level">Story level</Label>
          <p className="text-xs text-muted-foreground">
            Default CEFR level for generated stories (A1 easiest, C2 hardest).
          </p>
        </div>
        <Select
          id="story-level"
          value={localSettings.storyLevel}
          onChange={(e: ChangeEvent<HTMLSelectElement>) =>
            handleChange('storyLevel', e.target.value as StoryLevel)
          }
          className="w-20 shrink-0"
        >
          {STORY_LEVELS.map((l) => (
            <option key={l} value={l}>
              {l}
            </option>
          ))}
        </Select>
      </div>

      <div className="space-y-2">
        <Label htmlFor="en-bn-prefix">Translation prefix</Label>
        <Input
          id="en-bn-prefix"
          value={localSettings.translationPrefix}
          onChange={(e: ChangeEvent<HTMLInputElement>) =>
            handleChange('translationPrefix', e.target.value)
          }
          placeholder="bn:"
          className="w-24"
        />
      </div>

      {/* TTS Voice: the browser's voices are listed here; the phone's are chosen in Android. */}
      {hasVoicePicker() && <BrowserVoicePicker />}
      {!hasVoicePicker() && hasTTS() && platform === 'android' && (
        <div className="space-y-2">
          <Label>Phone voice</Label>
          <p className="text-xs text-muted-foreground">
            Speaker buttons use the phone&apos;s own voice, for free. Choose it, or add one for a
            language, in Android&apos;s text-to-speech settings.
          </p>
          <Button size="sm" variant="outline" onClick={openAndroidSpeechSettings}>
            Open text-to-speech settings
          </Button>
        </div>
      )}

      {/* The Android app owns its token; a phone has no other clients to hand it to. */}
      {platform !== undefined && platform !== 'android' && <ApiTokenSection />}
    </>
  );
}
