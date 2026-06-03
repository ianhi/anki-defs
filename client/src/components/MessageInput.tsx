import { useState, useRef, useEffect, useCallback, type KeyboardEvent } from 'react';
import { Button } from './ui/Button';
import { Send } from 'lucide-react';
import {
  type WordToken,
  parseWordTokens,
  toggleTokenInText,
  getTokenAtCursor,
  parseHighlightedWords,
  getCleanText,
  isEnglishToTarget as isEnglishToTargetMode,
} from '../lib/focus';
import { useSettingsStore } from '@/hooks/useSettings';
import { useLanguages } from '@/hooks/useAnki';

interface MessageInputProps {
  onSend: (message: string, mode?: 'english-to-target') => void;
  disabled?: boolean;
  placeholder?: string;
  initialValue?: string;
  onDraftChange?: (draft: string) => void;
}

export function MessageInput({
  onSend,
  disabled = false,
  placeholder,
  initialValue = '',
  onDraftChange,
}: MessageInputProps) {
  const [value, setValueRaw] = useState(initialValue);
  const draftTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const debouncedDraftChange = useCallback(
    (v: string) => {
      if (draftTimerRef.current) clearTimeout(draftTimerRef.current);
      draftTimerRef.current = setTimeout(() => onDraftChange?.(v), 500);
    },
    [onDraftChange]
  );
  const setValue = useCallback(
    (v: string) => {
      setValueRaw(v);
      debouncedDraftChange(v);
    },
    [debouncedDraftChange]
  );
  const [cursorPos, setCursorPos] = useState(0);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const defaultDeck = useSettingsStore((s) => s.settings.defaultDeck);
  const targetLanguage = useSettingsStore((s) => s.settings.targetLanguage);
  const translationPrefix = useSettingsStore((s) => s.settings.translationPrefix);
  const autoDetectEnglish = useSettingsStore((s) => s.settings.autoDetectEnglish);
  const resolveDeckLanguage = useSettingsStore((s) => s.resolveDeckLanguage);
  const { data: languages } = useLanguages();

  const activeLangCode = resolveDeckLanguage(defaultDeck) ?? targetLanguage;
  const activeLang = languages?.find((l) => l.code === activeLangCode);
  const targetLanguageLabel = activeLang?.nativeName || activeLang?.name || activeLangCode;
  const effectivePlaceholder = placeholder ?? `${targetLanguageLabel} word or sentence...`;

  const prefix = translationPrefix || 'bn:';
  const hasPrefix = value.trimStart().toLowerCase().startsWith(prefix.toLowerCase());
  // Auto-detect ("Latin script → English") only makes sense when the target
  // language uses a non-Latin script. For Latin-script targets (Spanish,
  // French, ...) the user must use the explicit prefix to signal translation.
  const targetIsLatinScript = (activeLang?.script ?? 'latin') === 'latin';
  const effectiveAutoDetect = autoDetectEnglish && !targetIsLatinScript;
  const isEnglishToTarget = isEnglishToTargetMode(value, prefix, effectiveAutoDetect);

  // Auto-resize on mount if there's a persisted draft
  useEffect(() => {
    const textarea = textareaRef.current;
    if (textarea && value) {
      textarea.style.height = 'auto';
      textarea.style.height = `${textarea.scrollHeight}px`;
    }
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Listen for external "set input" events (e.g. clicking a Bangla definition)
  useEffect(() => {
    const handler = (e: Event) => {
      const text = (e as globalThis.CustomEvent<string>).detail;
      if (text) {
        setValue(text);
        textareaRef.current?.focus();
      }
    };
    window.addEventListener('setInput', handler);
    return () => window.removeEventListener('setInput', handler);
  }, [setValue]);

  const handleSubmit = () => {
    const trimmed = value.trim();

    if (isEnglishToTarget) {
      // Strip prefix if present, keep ** markers for disambiguation
      const text = hasPrefix ? trimmed.slice(prefix.length).trim() : trimmed;
      if (text && !disabled) {
        onSend(text, 'english-to-target');
        setValue('');
        if (textareaRef.current) textareaRef.current.style.height = 'auto';
      }
      return;
    }

    if (trimmed && !disabled) {
      // Send raw text with ** markers — they are the source of truth for focus
      onSend(trimmed);
      setValue('');
      if (textareaRef.current) {
        textareaRef.current.style.height = 'auto';
      }
    }
  };

  const handleToggleAndRestoreCursor = (token: WordToken) => {
    const newValue = toggleTokenInText(value, token);
    setValue(newValue);

    // Place cursor after the toggled word (past closing ** and any space)
    const textarea = textareaRef.current;
    if (textarea) {
      let newCursorPos: number;
      if (token.highlighted) {
        // Was focused, now unfocused: ** removed, cursor after the clean word
        newCursorPos = token.start + token.word.length;
      } else {
        // Was unfocused, now focused: ** added, cursor after closing **
        newCursorPos = token.start + token.word.length + 4; // 4 = two **
        // Skip past space if one follows
        if (newValue[newCursorPos] === ' ') newCursorPos++;
      }
      setTimeout(() => {
        textarea.setSelectionRange(newCursorPos, newCursorPos);
        textarea.focus();
      }, 0);
    }
  };

  const handleFocusToggle = () => {
    const textarea = textareaRef.current;
    if (!textarea) return;

    const start = textarea.selectionStart;
    const end = textarea.selectionEnd;

    // No selection — toggle the word at cursor
    if (start === end) {
      const tokens = parseWordTokens(value);
      const token = getTokenAtCursor(tokens, start, value);
      if (token) handleToggleAndRestoreCursor(token);
      return;
    }

    // Has selection — trim trailing whitespace from selection, then find/build token
    let selEnd = end;
    while (selEnd > start && /\s/.test(value[selEnd - 1] ?? '')) selEnd--;
    if (selEnd === start) return;

    const selectedRaw = value.slice(start, selEnd);
    const selectedClean = selectedRaw.replace(/\*/g, '');
    if (!selectedClean) return;

    // Check if selection is inside ** markers
    const beforeStart = value.slice(Math.max(0, start - 2), start);
    const afterEnd = value.slice(selEnd, selEnd + 2);
    const isHighlighted = beforeStart === '**' && afterEnd === '**';

    const token: WordToken = {
      word: selectedClean,
      raw: isHighlighted ? '**' + selectedRaw + '**' : selectedRaw,
      highlighted: isHighlighted,
      start: isHighlighted ? start - 2 : start,
      end: isHighlighted ? selEnd + 2 : selEnd,
    };

    handleToggleAndRestoreCursor(token);
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    } else if (e.key === 'b' && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      handleFocusToggle();
    }
  };

  const handleInput = () => {
    const textarea = textareaRef.current;
    if (textarea) {
      textarea.style.height = 'auto';
      textarea.style.height = `${textarea.scrollHeight}px`;
    }
  };

  const handleSelectionChange = () => {
    const textarea = textareaRef.current;
    if (textarea) {
      setCursorPos(textarea.selectionStart);
    }
  };

  const wordTokens = parseWordTokens(value);
  const cursorToken = getTokenAtCursor(wordTokens, cursorPos, value);
  const previewToken = cursorToken && !cursorToken.highlighted ? cursorToken : null;
  const showFocusBar = value.trim().length > 0;

  const cleanText = getCleanText(value).trim();
  const hasSpaces = cleanText.includes(' ');
  const highlightedWords = parseHighlightedWords(value);
  // Show informational hint for multi-word input without highlights (non-English→target)
  const showSentenceHint = !isEnglishToTarget && hasSpaces && highlightedWords.length === 0;

  const handlePreviewTap = () => {
    if (previewToken) {
      handleToggleAndRestoreCursor(previewToken);
    }
  };

  const handleBadgeTap = (token: WordToken) => {
    handleToggleAndRestoreCursor(token);
  };

  // Get only the highlighted tokens for badge display
  const highlightedTokens = wordTokens.filter((t) => t.highlighted);

  return (
    <div className="border-t border-border p-2 sm:p-4">
      <div className="max-w-4xl mx-auto space-y-2">
        {isEnglishToTarget && (
          <div className="flex items-center gap-1.5 text-xs">
            <span className="px-1.5 py-0.5 rounded bg-blue-100 dark:bg-blue-900 text-blue-700 dark:text-blue-300 font-medium">
              EN → {targetLanguageLabel}
            </span>
            <span className="text-muted-foreground">
              {hasPrefix ? 'prefix detected' : 'auto-detected'}
              {hasSpaces && highlightedWords.length === 0 ? ' · tap words to disambiguate' : ''}
            </span>
          </div>
        )}
        {showFocusBar && (
          <div className="flex items-center gap-2 text-sm min-h-[28px]">
            <span className="text-muted-foreground shrink-0">Focus:</span>
            <div className="flex gap-1 flex-wrap items-center">
              {highlightedTokens.map((token) => (
                <button
                  key={`${token.start}-${token.word}`}
                  type="button"
                  onMouseDown={(e) => {
                    e.preventDefault();
                    handleBadgeTap(token);
                  }}
                  className="inline-flex items-center gap-1 px-2 py-0.5 bg-yellow-100 dark:bg-yellow-500/20 text-yellow-800 dark:text-yellow-200 rounded text-xs font-medium hover:bg-yellow-200 dark:hover:bg-yellow-500/30 transition-colors"
                  title="Tap to unfocus"
                >
                  {token.word}
                  <span className="text-yellow-500 dark:text-yellow-400 text-[10px] leading-none">
                    ✕
                  </span>
                </button>
              ))}
              {highlightedTokens.length === 0 && !previewToken && (
                <span className="text-xs text-muted-foreground italic">
                  tap a word below to mark as unknown
                </span>
              )}
              {previewToken && (
                <button
                  type="button"
                  onMouseDown={(e) => {
                    e.preventDefault();
                    handlePreviewTap();
                  }}
                  className="px-2 py-0.5 rounded text-xs font-medium border border-dashed border-yellow-400 dark:border-yellow-500/50 text-yellow-700 dark:text-yellow-300 bg-yellow-50 dark:bg-yellow-500/10 hover:bg-yellow-100 dark:hover:bg-yellow-500/20 transition-colors"
                >
                  + {previewToken.word}
                </button>
              )}
            </div>
          </div>
        )}
        <div className="flex gap-2 items-end">
          <textarea
            ref={textareaRef}
            value={value}
            onChange={(e) => setValue(e.target.value)}
            onKeyDown={handleKeyDown}
            onInput={handleInput}
            onSelect={handleSelectionChange}
            placeholder={effectivePlaceholder}
            disabled={disabled}
            rows={1}
            className={`flex-1 resize-none rounded-lg border bg-background px-3 py-2.5 sm:px-4 sm:py-3 text-base leading-relaxed max-h-[40vh] overflow-y-auto focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:opacity-50 ${isEnglishToTarget ? 'border-blue-400 dark:border-blue-600' : 'border-input'}`}
          />
          <Button
            onClick={handleSubmit}
            disabled={disabled || !value.trim()}
            className="h-[42px] w-[42px] sm:h-[46px] sm:w-[46px] shrink-0 rounded-lg"
          >
            <Send className="h-5 w-5" />
          </Button>
        </div>
        {showSentenceHint && (
          <p className="text-xs text-muted-foreground mt-1">
            Will translate sentence. Tap words to make flashcards instead.
          </p>
        )}
      </div>
    </div>
  );
}
