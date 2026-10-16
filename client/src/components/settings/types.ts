import type { Settings } from 'shared';

/** A settings edit: a patch, or a function of the latest draft (for async follow-ups). */
export type SettingsUpdate = Partial<Settings> | ((prev: Settings) => Partial<Settings>);

/** Props every tab receives from the `Settings` shell, which owns the draft. */
export interface SettingsTabProps {
  /** The editable copy. Save sends only the keys that differ from the loaded baseline. */
  draft: Settings;
  update: (change: SettingsUpdate) => void;
  /** True when the draft has unsaved changes (server-computed `_ttsEffective` is then stale). */
  dirty: boolean;
}
