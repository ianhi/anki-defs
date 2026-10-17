import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { authApi } from '@/lib/api/settings';
import { Button } from './ui/Button';
import { Input } from './ui/Input';
import { Label } from './ui/Label';

const TOKEN_KEY = ['api-token'];

// The server answers only requests from this computer. Every state renders the
// same rows (label, input + buttons, status line, hint) so nothing shifts.
export function ApiTokenSection() {
  const queryClient = useQueryClient();
  const { data, isLoading, isError } = useQuery({
    queryKey: TOKEN_KEY,
    queryFn: authApi.getToken,
    retry: false,
    staleTime: Infinity,
  });
  const [revealed, setRevealed] = useState(false);
  const [draft, setDraft] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const available = !isError && !isLoading && data !== undefined;
  const editing = draft !== null;

  const save = async (body: { token: string } | { rotate: true }) => {
    setBusy(true);
    setError('');
    try {
      const result = await authApi.setToken(body);
      queryClient.setQueryData(TOKEN_KEY, result);
      setDraft(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to update token');
    } finally {
      setBusy(false);
    }
  };

  const rotate = () => {
    if (
      window.confirm(
        'Generate a new token? Any script or device using the current token stops working.'
      )
    ) {
      void save({ rotate: true });
    }
  };

  const value = editing ? draft : (data?.token ?? '');

  return (
    <div className="space-y-2">
      <Label htmlFor="api-token">API token</Label>
      <div className="flex gap-2">
        <Input
          id="api-token"
          className="min-w-0 font-mono"
          type={revealed || editing ? 'text' : 'password'}
          value={available || editing ? value : ''}
          placeholder={isLoading ? '' : 'Available only from this computer'}
          readOnly={!editing}
          disabled={!available}
          autoComplete="off"
          spellCheck={false}
          onChange={(e) => setDraft(e.target.value)}
        />
        {editing ? (
          <>
            <Button size="sm" disabled={busy} onClick={() => void save({ token: draft })}>
              Save
            </Button>
            <Button size="sm" variant="outline" disabled={busy} onClick={() => setDraft(null)}>
              Cancel
            </Button>
          </>
        ) : (
          <>
            <Button
              size="sm"
              variant="outline"
              disabled={!available}
              onClick={() => setRevealed((r) => !r)}
            >
              {revealed ? 'Hide' : 'Show'}
            </Button>
            <Button size="sm" variant="outline" disabled={!available || busy} onClick={rotate}>
              Rotate
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={!available}
              onClick={() => setDraft(data?.token ?? '')}
            >
              Set
            </Button>
          </>
        )}
      </div>
      <p className="min-h-4 text-xs text-destructive">{error}</p>
      <p className="text-xs text-muted-foreground">
        Needed only by clients that are neither on this computer nor on your Tailscale network; they
        send it as an Authorization: Bearer header.
      </p>
    </div>
  );
}
