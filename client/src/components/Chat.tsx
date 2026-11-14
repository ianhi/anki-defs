import { useChat } from '@/hooks/useChat';
import { useCardDestination } from '@/hooks/useCardDestination';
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
  const { deck } = useCardDestination();

  const handleSend = (content: string, mode?: 'english-to-target') => {
    sendMessage(content, deck, undefined, mode);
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
