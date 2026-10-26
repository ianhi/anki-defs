import type { ChangeEvent } from 'react';
import type { ModelCapability } from 'shared';
import {
  isCustomModel,
  findModel,
  modelOptionText,
  modelsWithCapability,
  usePriceStore,
} from '@/lib/models';
import { Select } from '../ui/Select';
import { Label } from '../ui/Label';
import { Badge } from '../ui/Badge';

// Registry-driven model picker. A stored id that is not in the registry stays
// selectable (so it isn't silently replaced) with a note that cost may be unpriced.
// The detail row always occupies a line so changing selection never shifts layout.
export function ModelPicker({
  id,
  label,
  capability,
  value,
  onChange,
}: {
  id: string;
  label: string;
  capability: ModelCapability;
  value: string;
  onChange: (value: string) => void;
}) {
  usePriceStore((st) => st.prices); // re-render the labels when prices arrive
  const selected = findModel(value);
  const custom = isCustomModel(value);
  return (
    <div className="space-y-2">
      <Label htmlFor={id}>{label}</Label>
      <Select
        id={id}
        value={value}
        onChange={(e: ChangeEvent<HTMLSelectElement>) => onChange(e.target.value)}
      >
        {custom && <option value={value}>{value} (custom)</option>}
        {modelsWithCapability(capability).map((m) => (
          <option key={m.id} value={m.id}>
            {modelOptionText(m)}
          </option>
        ))}
      </Select>
      <div className="flex min-h-6 flex-wrap items-center gap-1">
        {custom ? (
          <p className="text-xs text-muted-foreground">
            Custom model id — its cost may display as unpriced.
          </p>
        ) : (
          selected?.capabilities.map((c) => (
            <Badge key={c} variant="outline" className="px-1.5 py-0 font-normal">
              {c}
            </Badge>
          ))
        )}
      </div>
    </div>
  );
}
