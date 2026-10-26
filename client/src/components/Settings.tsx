import { useCallback, useEffect, useMemo, useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { settingsApi } from '@/lib/api/settings';
import { useSettingsStore } from '@/hooks/useSettings';
import { diffSettings, rebaseDraft } from '@/lib/languages';
import type { Settings as SettingsType } from 'shared';
import { Loader2 } from 'lucide-react';
import { Button } from './ui/Button';
import { KeyringWarning } from './KeyringWarning';
import { AiAudioTab } from './settings/AiAudioTab';
import { AnkiTab } from './settings/AnkiTab';
import { DebugTab } from './settings/DebugTab';
import { LanguagesTab } from './settings/LanguagesTab';
import { PreferencesTab } from './settings/PreferencesTab';
import type { SettingsUpdate } from './settings/types';

export type SettingsTab = 'languages' | 'ai' | 'anki' | 'preferences' | 'debug';

const TABS: { id: SettingsTab; label: string }[] = [
  { id: 'languages', label: 'Languages' },
  { id: 'ai', label: 'AI & Audio' },
  { id: 'anki', label: 'Anki' },
  { id: 'preferences', label: 'Preferences' },
  { id: 'debug', label: 'Debug' },
];

/**
 * Settings modal shell: owns the draft, the loaded baseline and Save. Each tab lives in
 * `components/settings/`. Save sends only the keys that differ from the baseline.
 */
export function Settings({ initialTab = 'languages' }: { initialTab?: SettingsTab }) {
  const queryClient = useQueryClient();
  const loadSettings = useSettingsStore((s) => s.loadSettings);
  const [baseline, setBaseline] = useState<SettingsType | null>(null);
  const [draft, setDraft] = useState<SettingsType | null>(null);
  const [keyringAvailable, setKeyringAvailable] = useState(true);
  const [showInsecureWarning, setShowInsecureWarning] = useState(false);
  const [activeTab, setActiveTab] = useState<SettingsTab>(initialTab);

  // Another device may have changed settings: fetch on every open and when this tab comes
  // back (a free GET); a draft in progress is three-way merged by `rebaseDraft`.
  const { data: serverSettings, isLoading } = useQuery({
    queryKey: ['settings'],
    queryFn: settingsApi.get,
    staleTime: 0,
    refetchOnWindowFocus: true,
  });

  useEffect(() => {
    if (!serverSettings) return;
    if ('_keyringAvailable' in serverSettings) {
      setKeyringAvailable(serverSettings._keyringAvailable as boolean);
    }
    loadSettings(serverSettings);
    setDraft((prev) =>
      prev && baseline ? rebaseDraft(baseline, prev, serverSettings) : serverSettings
    );
    setBaseline(serverSettings);
    // `baseline` is read only to merge; this effect must run on new server data alone.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [serverSettings, loadSettings]);

  const patch = useMemo(
    () => (baseline && draft ? diffSettings(baseline, draft) : {}),
    [baseline, draft]
  );
  const hasChanges = Object.keys(patch).length > 0;

  const updateMutation = useMutation({
    mutationFn: settingsApi.update,
    onSuccess: (data) => {
      if ('_keyringAvailable' in data) {
        setKeyringAvailable(data._keyringAvailable as boolean);
      }
      loadSettings(data);
      // The server masks the API key; keep what the user typed in both copies (no phantom diff).
      const next = { ...data, openRouterApiKey: draft?.openRouterApiKey ?? data.openRouterApiKey };
      setBaseline(next);
      setDraft(next);
      setShowInsecureWarning(false);
      queryClient.invalidateQueries({ queryKey: ['settings'] });
    },
    onError: (error) => {
      if (error.message.includes('plain text') || error.message.includes('insecure')) {
        setShowInsecureWarning(true);
      }
    },
  });

  const update = useCallback((change: SettingsUpdate) => {
    setDraft((prev) => {
      if (!prev) return prev;
      return { ...prev, ...(typeof change === 'function' ? change(prev) : change) };
    });
  }, []);

  const handleSave = (insecureConsent = false) => {
    updateMutation.mutate(
      insecureConsent
        ? ({ ...patch, _insecureStorageConsent: true } as Partial<SettingsType>)
        : patch
    );
  };

  const handleReset = () => setDraft(baseline);

  if (isLoading || !draft) {
    return (
      <div className="p-4 flex items-center justify-center">
        <Loader2 className="h-6 w-6 animate-spin" />
      </div>
    );
  }

  const tabProps = { draft, update, dirty: hasChanges };

  return (
    <div className="flex flex-col flex-1 min-h-0">
      {/* Tab bar */}
      <div className="flex border-b border-border flex-shrink-0 overflow-x-auto">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            className={`px-3 sm:px-4 py-2.5 text-sm font-medium whitespace-nowrap transition-colors ${
              activeTab === tab.id
                ? 'border-b-2 border-primary text-foreground'
                : 'text-muted-foreground hover:text-foreground'
            }`}
            onClick={() => setActiveTab(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Tab content — scrollable */}
      <div className="p-4 space-y-5 overflow-y-auto flex-1 min-h-0">
        {activeTab === 'languages' && <LanguagesTab {...tabProps} />}
        {activeTab === 'ai' && <AiAudioTab {...tabProps} keyringAvailable={keyringAvailable} />}
        {activeTab === 'anki' && <AnkiTab {...tabProps} />}
        {activeTab === 'preferences' && <PreferencesTab {...tabProps} />}
        {activeTab === 'debug' && <DebugTab />}
      </div>

      {/* Sticky footer — always visible */}
      <div className="border-t border-border p-4 flex-shrink-0 space-y-3">
        {showInsecureWarning && (
          <KeyringWarning
            onConfirm={() => handleSave(true)}
            onCancel={() => setShowInsecureWarning(false)}
            saving={updateMutation.isPending}
          />
        )}

        {!showInsecureWarning && (
          <div className="flex gap-2">
            <Button onClick={() => handleSave()} disabled={!hasChanges || updateMutation.isPending}>
              {updateMutation.isPending ? (
                <>
                  <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                  Saving...
                </>
              ) : (
                'Save Changes'
              )}
            </Button>
            <Button variant="outline" onClick={handleReset} disabled={!hasChanges}>
              Discard changes
            </Button>
          </div>
        )}

        {updateMutation.isError && !showInsecureWarning && (
          <p className="text-sm text-destructive">Failed to save settings. Please try again.</p>
        )}
      </div>
    </div>
  );
}
