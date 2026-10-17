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
