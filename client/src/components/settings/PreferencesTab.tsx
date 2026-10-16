import type { ChangeEvent } from 'react';
import type { Settings as SettingsType } from 'shared';
import { hasTTS } from '@/lib/tts';
import { Input } from '../ui/Input';
import { Label } from '../ui/Label';
import { ApiTokenSection } from '../ApiTokenSection';
import { BrowserVoicePicker } from './BrowserVoicePicker';
import { ThemeSelector } from './ThemeSelector';
import type { SettingsTabProps } from './types';

export function PreferencesTab({ draft: localSettings, update }: SettingsTabProps) {
  const handleChange = <K extends keyof SettingsType>(key: K, value: SettingsType[K]) =>
    update({ [key]: value } as Partial<SettingsType>);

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

      {/* TTS Voice */}
      {hasTTS() && <BrowserVoicePicker />}

      <ApiTokenSection />
    </>
  );
}
