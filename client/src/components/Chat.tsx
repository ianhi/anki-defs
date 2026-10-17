import { useEffect, useState } from 'react';
import { useChat } from '@/hooks/useChat';
import { useSettingsStore } from '@/hooks/useSettings';
import { MessageList } from './MessageList';
import { MessageInput } from './MessageInput';

export function Chat() {
  const {
    messages,
    isStreaming,
    streamingIds,
    inputDraft,
    setInputDraft,
    sendMessage,
    retryWithContext,
    chooseSpelling,
  } = useChat();
  const defaultDeck = useSettingsStore((s) => s.settings.defaultDeck);
  const [sharedText, setSharedText] = useState<string | null>(null);

  useEffect(() => {
    const handler = (e: Event) => {
      const text = (e as globalThis.CustomEvent<string>).detail;
      if (text) setSharedText(text);
    };
    window.addEventListener('sharedText', handler);
    return () => window.removeEventListener('sharedText', handler);
  }, []);

  useEffect(() => {
    if (sharedText && !isStreaming) {
      sendMessage(sharedText, defaultDeck);
      setSharedText(null);
    }
  }, [sharedText, isStreaming, sendMessage, defaultDeck]);

  const handleSend = (content: string, mode?: 'english-to-target') => {
    sendMessage(content, defaultDeck, undefined, mode);
  };

  return (
    <div className="flex-1 flex flex-col overflow-hidden">
      <MessageList
        messages={messages}
        isStreaming={isStreaming}
        streamingIds={streamingIds}
        retryWithContext={retryWithContext}
        chooseSpelling={chooseSpelling}
      />
      <MessageInput onSend={handleSend} initialValue={inputDraft} onDraftChange={setInputDraft} />
    </div>
  );
}
