import { useState } from 'react';
import { MessageSquare, RefreshCw } from 'lucide-react';
import { Button } from '../ui/Button';

interface RetryWithContextProps {
  onSubmit: (context: string) => void;
}

/** "Not right? Add context..." link that expands into a one-line input and Re-ask button. */
export function RetryWithContext({ onSubmit }: RetryWithContextProps) {
  const [showRetryInput, setShowRetryInput] = useState(false);
  const [retryContext, setRetryContext] = useState('');

  const submit = () => {
    if (retryContext.trim()) {
      onSubmit(retryContext.trim());
      setRetryContext('');
      setShowRetryInput(false);
    }
  };

  return (
    <div className="px-3 pb-2.5 sm:px-6 sm:pb-3">
      {showRetryInput ? (
        <div className="flex gap-2 items-center">
          <input
            type="text"
            value={retryContext}
            onChange={(e) => setRetryContext(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') submit();
            }}
            placeholder="Add context (e.g. 'colloquial for snatching')"
            className="flex-1 text-sm bg-muted border border-input rounded px-2.5 py-1.5 min-w-0"
            autoFocus
          />
          <Button
            size="sm"
            variant="outline"
            className="h-8 text-xs flex-shrink-0"
            disabled={!retryContext.trim()}
            onClick={submit}
          >
            <RefreshCw className="h-3 w-3 mr-1" />
            Re-ask
          </Button>
        </div>
      ) : (
        <button
          className="text-xs text-muted-foreground hover:text-foreground transition-colors flex items-center gap-1"
          onClick={() => setShowRetryInput(true)}
        >
          <MessageSquare className="h-3 w-3" />
          Not right? Add context...
        </button>
      )}
    </div>
  );
}
