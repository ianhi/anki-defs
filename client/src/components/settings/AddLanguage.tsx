import { useState, type ChangeEvent } from 'react';
import type { LanguageEntry } from 'shared';
import type { LanguageFile } from '@/lib/languages';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { Label } from '../ui/Label';
import { LanguageDropdown } from '../LanguageDropdown';

/** "+ Add language": the file-backed list (minus those already added) plus Custom... */
export function AddLanguage({
  files,
  entries,
  onAdd,
  onAddCustom,
}: {
  files: LanguageFile[] | undefined;
  entries: LanguageEntry[];
  onAdd: (code: string) => void;
  onAddCustom: (code: string, name: string) => void;
}) {
  const [custom, setCustom] = useState(false);
  const [name, setName] = useState('');
  const [code, setCode] = useState('');

  const trimmedCode = code.trim();
  const duplicate =
    entries.some((e) => e.code === trimmedCode) ||
    Boolean(files?.some((f) => f.code === trimmedCode));
  const valid = name.trim() !== '' && trimmedCode !== '' && !duplicate;

  return (
    <div className="space-y-2">
      <Label htmlFor="add-language">Add language</Label>
      <LanguageDropdown
        id="add-language"
        value=""
        languages={files}
        customLanguages={[]}
        exclude={entries.map((e) => e.code)}
        placeholder="+ Add language..."
        onChange={onAdd}
        onCustom={() => setCustom(true)}
      />
      {custom && (
        <div className="space-y-2 rounded-md border border-input p-3">
          <p className="text-xs font-medium">Custom language</p>
          <div className="flex gap-2">
            <Input
              placeholder="Language name"
              value={name}
              onChange={(e: ChangeEvent<HTMLInputElement>) => setName(e.target.value)}
              className="flex-1"
            />
            <Input
              placeholder="Code (e.g. hi)"
              value={code}
              onChange={(e: ChangeEvent<HTMLInputElement>) => setCode(e.target.value)}
              className="w-28"
            />
          </div>
          <p className="text-xs text-yellow-600 dark:text-yellow-400">
            Custom languages use generic prompts without language-specific rules.
          </p>
          {duplicate && (
            <p className="text-xs text-destructive">That code is already a language here.</p>
          )}
          <div className="flex gap-2">
            <Button
              size="sm"
              disabled={!valid}
              onClick={() => {
                onAddCustom(trimmedCode, name.trim());
                setCustom(false);
                setName('');
                setCode('');
              }}
            >
              Add
            </Button>
            <Button size="sm" variant="outline" onClick={() => setCustom(false)}>
              Cancel
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
