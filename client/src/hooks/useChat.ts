import { useCallback, useRef } from 'react';
import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';
import { chatApi } from '@/lib/api/chat';
import { generateId } from '@/lib/utils';
import { parseHighlightedWords, getCleanText } from '@/lib/focus';
import { useSettingsStore } from '@/hooks/useSettings';
import { chatDeck } from '@/lib/languages';
import type { Message, NotFoundData } from 'shared';
import { assertNever } from 'shared';
import { useTokenUsage } from './useTokenUsage';
import { CHAT_STORAGE_KEY } from '@/lib/storage-keys';
import { sharedStateStorage, usePopupLanguage } from '@/lib/popupPage';

// The popup page keeps its own lookups in memory: it neither reads nor writes Chat's.
const chatStorage = sharedStateStorage(false);

// Pre-read persisted state synchronously to avoid layout shift on hydration
const _persisted = (() => {
  try {
    const raw = chatStorage.getItem(CHAT_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      return parsed?.state as { messages?: Message[]; inputDraft?: string } | undefined;
    }
  } catch {
    /* empty */
  }
  return undefined;
})();

interface ChatState {
  messages: Message[];
  /** Ids of assistant messages whose stream is in flight. Not persisted. */
  streamingIds: string[];
  inputDraft: string;
  setMessages: (updater: Message[] | ((prev: Message[]) => Message[])) => void;
  setInputDraft: (draft: string) => void;
  clearMessages: () => void;
  startStream: (msgId: string) => void;
  finishStream: (msgId: string) => void;
}

export const useChatStore = create<ChatState>()(
  persist(
    (set) => ({
      messages: _persisted?.messages ?? [],
      streamingIds: [],
      inputDraft: _persisted?.inputDraft ?? '',
      setMessages: (updater) =>
        set((state) => ({
          messages: typeof updater === 'function' ? updater(state.messages) : updater,
        })),
      setInputDraft: (draft) => set({ inputDraft: draft }),
      clearMessages: () => set({ messages: [], streamingIds: [], inputDraft: '' }),
      startStream: (msgId) =>
        set((state) => ({
          streamingIds: state.streamingIds.includes(msgId)
            ? state.streamingIds
            : [...state.streamingIds, msgId],
        })),
      finishStream: (msgId) =>
        set((state) => ({ streamingIds: state.streamingIds.filter((id) => id !== msgId) })),
    }),
    {
      name: CHAT_STORAGE_KEY,
      storage: createJSONStorage(() => chatStorage),
      partialize: (state) => ({
        messages: state.messages,
        inputDraft: state.inputDraft,
      }),
    }
  )
);

/**
 * The deck a retry or a "did you mean" chip looks up in, read at the tap: the Chat deck of the
 * popup's language on the popup page, else of the active language.
 */
function retryDeck(): string {
  const popupLanguage = usePopupLanguage.getState().language;
  return chatDeck(useSettingsStore.getState().settings, popupLanguage ?? undefined);
}

/** Set an error on a specific assistant message. */
function setMessageError(setMessages: ChatState['setMessages'], msgId: string, error: string) {
  setMessages((prev) => prev.map((msg) => (msg.id === msgId ? { ...msg, error } : msg)));
}

/** Record a `not_found` event: a plain notice, or "did you mean" chips for an ambiguous misspelling. */
function addNotFound(setMessages: ChatState['setMessages'], msgId: string, data: NotFoundData) {
  setMessages((prev) =>
    prev.map((msg) => {
      if (msg.id !== msgId) return msg;
      if (data.spellingSuggestion) {
        return {
          ...msg,
          spellingSuggestions: [...(msg.spellingSuggestions || []), data.spellingSuggestion],
        };
      }
      return { ...msg, notFoundNotices: [...(msg.notFoundNotices || []), data.message] };
    })
  );
}

export function useChat() {
  const {
    messages,
    streamingIds,
    inputDraft,
    setMessages,
    setInputDraft,
    clearMessages,
    startStream,
    finishStream,
  } = useChatStore();

  const isStreaming = streamingIds.length > 0;

  // One AbortController per streaming assistant message, so streams abort independently
  const controllersRef = useRef(new Map<string, AbortController>());

  /** Register a new stream for a message (aborting any stream already running for it). */
  const beginStream = useCallback(
    (msgId: string) => {
      controllersRef.current.get(msgId)?.abort();
      const controller = new AbortController();
      controllersRef.current.set(msgId, controller);
      startStream(msgId);
      return controller;
    },
    [startStream]
  );

  /** Clear a message's indicator, unless a newer stream has since replaced this one. */
  const endStream = useCallback(
    (msgId: string, controller: AbortController) => {
      if (controllersRef.current.get(msgId) !== controller) return;
      controllersRef.current.delete(msgId);
      finishStream(msgId);
    },
    [finishStream]
  );

  /** Abort one message's stream without touching the others. */
  const stopMessage = useCallback(
    (msgId: string) => {
      controllersRef.current.get(msgId)?.abort();
      controllersRef.current.delete(msgId);
      finishStream(msgId);
    },
    [finishStream]
  );

  const sendMessage = useCallback(
    async (content: string, deck?: string, userContext?: string, mode?: 'english-to-target') => {
      // content has ** markers — extract highlighted words for API, keep raw for display
      const highlightedWords = parseHighlightedWords(content);
      const cleanText = getCleanText(content);

      const userMsgId = generateId();
      const assistantMsgId = generateId();

      const userMessage: Message = {
        id: userMsgId,
        role: 'user',
        content, // Raw text with ** markers — source of truth for display
        timestamp: Date.now(),
      };

      const assistantMessage: Message = {
        id: assistantMsgId,
        role: 'assistant',
        content: '',
        timestamp: Date.now(),
        originalQuery: cleanText,
      };

      setMessages((prev) => [...prev, userMessage, assistantMessage]);
      const controller = beginStream(assistantMsgId);

      try {
        // Send clean text + extracted words to API
        const apiHighlightedWords = highlightedWords.length > 0 ? highlightedWords : undefined;
        for await (const event of chatApi.stream(
          cleanText,
          deck,
          apiHighlightedWords,
          userContext,
          mode,
          controller.signal
        )) {
          switch (event.type) {
            case 'card_preview':
              setMessages((prev) =>
                prev.map((msg) =>
                  msg.id === assistantMsgId
                    ? {
                        ...msg,
                        cardPreviews: [...(msg.cardPreviews || []), event.data],
                      }
                    : msg
                )
              );
              break;
            case 'not_found':
              addNotFound(setMessages, assistantMsgId, event.data);
              break;
            case 'usage':
              useTokenUsage.getState().addUsage(event.data);
              setMessages((prev) =>
                prev.map((msg) => {
                  if (msg.id !== assistantMsgId) return msg;
                  const existing = msg.tokenUsage;
                  if (existing) {
                    return {
                      ...msg,
                      tokenUsage: {
                        ...existing,
                        inputTokens: existing.inputTokens + event.data.inputTokens,
                        outputTokens: existing.outputTokens + event.data.outputTokens,
                      },
                    };
                  }
                  return { ...msg, tokenUsage: event.data };
                })
              );
              break;
            case 'text':
              setMessages((prev) =>
                prev.map((msg) =>
                  msg.id === assistantMsgId ? { ...msg, content: event.data } : msg
                )
              );
              break;
            case 'error':
              setMessageError(setMessages, assistantMsgId, event.data);
              break;
            case 'circuit_open':
              // The banner (shown by the API layer) has the full notice.
              setMessageError(setMessages, assistantMsgId, event.data.message);
              break;
            case 'done':
              break;
            default:
              assertNever(event);
          }
        }
      } catch (err) {
        if (err instanceof Error && err.name === 'AbortError') return;
        const errorMsg = err instanceof Error ? err.message : 'An error occurred';
        setMessageError(setMessages, assistantMsgId, errorMsg);
      } finally {
        endStream(assistantMsgId, controller);
      }
    },
    [setMessages, beginStream, endStream]
  );

  const retryWithContext = useCallback(
    async (assistantMsgId: string, context: string) => {
      // Find the assistant message and the preceding user message
      const msgs = useChatStore.getState().messages;
      const assistantMsg = msgs.find((m) => m.id === assistantMsgId);
      if (!assistantMsg) return;

      // Find preceding user message to get original query and highlighted words
      let originalQuery = assistantMsg.originalQuery;
      let retryHighlightedWords: string[] | undefined;
      const assistantIdx = msgs.indexOf(assistantMsg);
      for (let i = assistantIdx - 1; i >= 0; i--) {
        const m = msgs[i];
        if (m && m.role === 'user') {
          if (!originalQuery) originalQuery = getCleanText(m.content);
          const hw = parseHighlightedWords(m.content);
          if (hw.length > 0) retryHighlightedWords = hw;
          break;
        }
      }
      if (!originalQuery) return;

      const refinements = [...(assistantMsg.refinements || []), context];

      // Send all accumulated refinements as structured userContext
      const userContext = refinements.join('; ');

      // Reset the assistant message and add refinement
      setMessages((prev) =>
        prev.map((msg) =>
          msg.id === assistantMsgId
            ? {
                ...msg,
                content: '',
                cardPreviews: undefined,
                notFoundNotices: undefined,
                spellingSuggestions: undefined,
                tokenUsage: undefined,
                error: undefined,
                refinements,
                originalQuery,
              }
            : msg
        )
      );
      const controller = beginStream(assistantMsgId);

      try {
        for await (const event of chatApi.stream(
          originalQuery,
          retryDeck(),
          retryHighlightedWords,
          userContext,
          undefined,
          controller.signal
        )) {
          switch (event.type) {
            case 'card_preview':
              setMessages((prev) =>
                prev.map((msg) =>
                  msg.id === assistantMsgId
                    ? {
                        ...msg,
                        cardPreviews: [...(msg.cardPreviews || []), event.data],
                      }
                    : msg
                )
              );
              break;
            case 'not_found':
              addNotFound(setMessages, assistantMsgId, event.data);
              break;
            case 'usage':
              useTokenUsage.getState().addUsage(event.data);
              setMessages((prev) =>
                prev.map((msg) => {
                  if (msg.id !== assistantMsgId) return msg;
                  const existing = msg.tokenUsage;
                  if (existing) {
                    return {
                      ...msg,
                      tokenUsage: {
                        ...existing,
                        inputTokens: existing.inputTokens + event.data.inputTokens,
                        outputTokens: existing.outputTokens + event.data.outputTokens,
                      },
                    };
                  }
                  return { ...msg, tokenUsage: event.data };
                })
              );
              break;
            case 'text':
              setMessages((prev) =>
                prev.map((msg) =>
                  msg.id === assistantMsgId ? { ...msg, content: event.data } : msg
                )
              );
              break;
            case 'error':
              setMessageError(setMessages, assistantMsgId, event.data);
              break;
            case 'circuit_open':
              // The banner (shown by the API layer) has the full notice.
              setMessageError(setMessages, assistantMsgId, event.data.message);
              break;
            case 'done':
              break;
            default:
              assertNever(event);
          }
        }
      } catch (err) {
        if (err instanceof Error && err.name === 'AbortError') return;
        const errorMsg = err instanceof Error ? err.message : 'An error occurred';
        setMessageError(setMessages, assistantMsgId, errorMsg);
      } finally {
        endStream(assistantMsgId, controller);
      }
    },
    [setMessages, beginStream, endStream]
  );

  /**
   * The user tapped a "did you mean" chip: re-run the same lookup with the corrected
   * word, keeping the rest of their input and its ** highlights. Exactly one new
   * request per tap; nothing here runs automatically.
   */
  const chooseSpelling = useCallback(
    (assistantMsgId: string, misspelled: string, replacement: string) => {
      const msgs = useChatStore.getState().messages;
      const idx = msgs.findIndex((m) => m.id === assistantMsgId);
      const userMsg = msgs
        .slice(0, Math.max(idx, 0))
        .reverse()
        .find((m) => m.role === 'user');
      if (!userMsg || !userMsg.content.includes(misspelled)) return;
      const corrected = userMsg.content.replace(misspelled, () => replacement);
      return sendMessage(corrected, retryDeck());
    },
    [sendMessage]
  );

  const clearChat = useCallback(() => {
    // Abort all active streams
    for (const controller of controllersRef.current.values()) {
      controller.abort();
    }
    controllersRef.current.clear();
    clearMessages();
  }, [clearMessages]);

  return {
    messages,
    isStreaming,
    streamingIds,
    stopMessage,
    inputDraft,
    setInputDraft,
    sendMessage,
    retryWithContext,
    chooseSpelling,
    clearMessages: clearChat,
  };
}
