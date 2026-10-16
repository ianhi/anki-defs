import { useState } from 'react';
import { Wrench } from 'lucide-react';
import { useNoteTypeHealth } from '@/hooks/useAnki';
import { Label } from '../ui/Label';
import { Button } from '../ui/Button';
import { clearHealthDismissals } from '../NoteTypeHealth';

export function NoteTypeRepairButton() {
  const { data, isLoading } = useNoteTypeHealth();
  const [cleared, setCleared] = useState(false);
  const issueCount = data?.issues?.length ?? 0;

  return (
    <div className="space-y-2">
      <Label>Note type health</Label>
      <p className="text-xs text-muted-foreground">
        Check if your Anki note types have the latest templates, fields, and CSS.
      </p>
      <Button
        variant="outline"
        size="sm"
        disabled={isLoading}
        onClick={() => {
          clearHealthDismissals();
          setCleared(true);
        }}
      >
        <Wrench className="h-3.5 w-3.5 mr-1.5" />
        {cleared
          ? issueCount > 0
            ? `${issueCount} issue${issueCount > 1 ? 's' : ''} found — close settings to review`
            : 'All note types up to date'
          : 'Check for updates'}
      </Button>
    </div>
  );
}
