import { useCallback, useEffect, useMemo, useState } from 'react';
import { X } from 'lucide-react';
import type { LanguageEntry, WordMarkState } from 'shared';
import { useChat } from '@/hooks/useChat';
import { useSettingsStore } from '@/hooks/useSettings';
import { useLanguages } from '@/hooks/useAnki';
import { initSessionCards } from '@/hooks/useSessionCards';
import { chatDeck } from '@/lib/languages';
import { detectScript } from '@/lib/detectScript';
import { tokenizePassage, type TokenizeResult } from '@/lib/tokenize';
import {
  closePopup,
  fragmentWithoutRun,
  parsePopupFragment,
  POPUP_SELECTION_CHARS,
  usePopupLanguage,
  type PopupSelection,
} from '@/lib/popupPage';
import { MessageList } from './MessageList';
import { SentenceView } from './reader/SentenceView';
import { CircuitBreakerBanner } from './CircuitBreakerBanner';
import { UnauthorizedBanner } from './UnauthorizedBanner';
import { AnkiDroidBanner } from './AnkiDroidBanner';
import { Button } from './ui/Button';
import { Input } from './ui/Input';

/** Intents whose open-time lookup has started: a remount (or StrictMode's second run) is not a tap. */
const startedIntents = new Set<string>();

interface LanguageScript {
  code: string;
  script?: string;
}

/**
 * The studied language a selection is written in: among the user's languages, those whose script
 * the text is in, the active one first. A string is the reason there is none.
 */
export function popupLanguage(
  text: string,
  languages: LanguageEntry[],
  activeLanguage: string,
  files: LanguageScript[]
): { code: string } | string {
  const script = detectScript(text, 1);
  if (script === 'unknown') return 'The selection has no letters to look up.';
  const scriptOf = (code: string) =>
    (files.find((f) => f.code === code) ?? files.find((f) => f.code === code.split('-')[0]))
      ?.script;
  const matches = languages.filter((l) => scriptOf(l.code) === script).map((l) => l.code);
  const code = matches.includes(activeLanguage) ? activeLanguage : matches[0];
  if (!code) {
    return `This looks like ${script[0]?.toUpperCase()}${script.slice(1)} script, and none of your languages is written in it.`;
  }
  return { code };
}

/** `text` with the word at `offset` marked `**…**`, as Chat sends a highlighted word. */
function markWord(text: string, offset: number, word: string): string {
  return `${text.slice(0, offset)}**${word}**${text.slice(offset + word.length)}`;
}

/** The sentences holding the chosen words, each word marked: one lookup for all of them. */
export function markChosen(tokenized: TokenizeResult, chosen: Iterable<number>): string {
  const starts = new Set(chosen);
  return tokenized.sentences
    .filter((range) => range.tokens.some((t) => starts.has(t.start)))
    .map((range) =>
      range.tokens
        .filter((t) => starts.has(t.start))
        .reverse()
        .reduce((text, t) => markWord(text, t.start - range.start, t.text), range.text)
        .trim()
    )
    .join(' ');
}

/**
 * The Android popup (`/popup`): the text selected in another app, looked up with Chat's lookup
 * and shown with Chat's answer and card previews. A single word: choosing "Defs" in the
 * selection menu was the tap, so it is looked up once on open (only when the host says `run=1`,
 * once per intent), and takes an optional pasted sentence. A sentence: nothing is called on open;
 * the user taps the words they want (free) and looks them up together with their sentence (one
 * paid call), or looks up the whole sentence. Lookups live in memory only: the popup never writes
 * the main window's stores (`lib/popupPage.ts`).
 */
export function Popup() {
  const [parsed] = useState(() => parsePopupFragment(window.location.hash));
  const selection = typeof parsed === 'number' ? null : parsed;
  useEffect(() => initSessionCards(), []);

  const settings = useSettingsStore((s) => s.settings);
  const settingsLoaded = useSettingsStore((s) => s.isLoaded);
  const { data: files } = useLanguages();
  const resolved = useMemo(() => {
    if (!selection || !settingsLoaded || !files) return null;
    return popupLanguage(selection.text, settings.languages, settings.activeLanguage, files);
  }, [selection, settingsLoaded, files, settings.languages, settings.activeLanguage]);
  const language = resolved && typeof resolved !== 'string' ? resolved.code : null;
  const tokenized = useMemo(
    () => (selection && language ? tokenizePassage(selection.text, language) : null),
    [selection, language]
  );
  const isSentence = (tokenized?.tokens.length ?? 0) > 1;
  useEffect(() => {
    usePopupLanguage.setState({ language });
  }, [language]);

  const {
    messages,
    isStreaming,
    streamingIds,
    sendMessage,
    retryWithContext,
    chooseSpelling,
    clearMessages,
  } = useChat();
  const lookUp = useCallback(
    (content: string) => {
      if (!language) return;
      void sendMessage(content, chatDeck(useSettingsStore.getState().settings, language));
    },
    [language, sendMessage]
  );

  // A single word: the one lookup choosing "Defs" paid for. `startedIntents` brakes a remount;
  // dropping `run` from the URL brakes a reload. A sentence waits for the user's words.
  useEffect(() => {
    if (!selection?.run || !language || !tokenized || startedIntents.has(selection.id)) return;
    startedIntents.add(selection.id);
    window.history.replaceState(null, '', window.location.pathname + fragmentWithoutRun(selection));
    if (tokenized.tokens.length <= 1) lookUp(selection.text);
  }, [selection, language, tokenized, lookUp]);

  // Closing stops any lookup still streaming (it stops spending); finished cards were shown.
  const close = () => {
    clearMessages();
    closePopup();
  };

  return (
    <div className="fixed inset-0 flex flex-col h-dvh bg-background">
      <UnauthorizedBanner />
      <CircuitBreakerBanner />
      <AnkiDroidBanner />
      <header className="flex items-center justify-between px-3 py-1.5 border-b border-border flex-shrink-0">
        <span className="font-medium">Defs</span>
        <Button variant="ghost" size="icon" onClick={close} title="Close" aria-label="Close">
          <X className="h-5 w-5" />
        </Button>
      </header>
      {typeof parsed === 'number' ? (
        <Notice
          text={`That selection is ${parsed} characters long; Defs looks up at most ${POPUP_SELECTION_CHARS}. Select one sentence, then choose Defs.`}
        />
      ) : !selection ? (
        <Notice text="Nothing was selected. Select a word or a sentence, then choose Defs." />
      ) : typeof resolved === 'string' ? (
        <Notice text={resolved} />
      ) : !language || !tokenized ? (
        <Notice text="Loading…" />
      ) : (
        <>
          <Selection
            selection={selection}
            tokenized={tokenized}
            started={isSentence || selection.run || messages.length > 0}
            onLookUp={(content) => {
              startedIntents.add(selection.id);
              lookUp(content);
            }}
          />
          {messages.length > 0 && (
            <MessageList
              messages={messages}
              isStreaming={isStreaming}
              streamingIds={streamingIds}
              retryWithContext={retryWithContext}
              chooseSpelling={chooseSpelling}
            />
          )}
        </>
      )}
    </div>
  );
}

function Notice({ text }: { text: string }) {
  return <p className="p-4 text-sm text-muted-foreground">{text}</p>;
}

/**
 * The selection above the answers. A sentence: tapping a word chooses it (free; a second tap
 * unchooses it) and one button looks up the chosen words with their sentences; a word already
 * looked up can't be chosen again. With nothing chosen, the button looks up the whole sentence
 * (once). One word: a field for the sentence it came from. A single word reopened without
 * `run`: the Look up button.
 */
function Selection({
  selection,
  tokenized,
  started,
  onLookUp,
}: {
  selection: PopupSelection;
  tokenized: TokenizeResult;
  started: boolean;
  onLookUp: (content: string) => void;
}) {
  const passage = selection.text;
  const [chosen, setChosen] = useState<ReadonlySet<number>>(new Set());
  const [lookedUp, setLookedUp] = useState<ReadonlyMap<number, string>>(new Map());
  const [wholeDone, setWholeDone] = useState(false);
  const [sentence, setSentence] = useState('');
  const marks = useMemo(
    () =>
      new Map<string, WordMarkState>(
        [...lookedUp.values()].map((w) => [w.toLowerCase(), 'lookedUp'])
      ),
    [lookedUp]
  );

  const onTokenTap = (tokenStart: number) => {
    if (lookedUp.has(tokenStart)) return;
    setChosen((prev) => {
      const next = new Set(prev);
      if (!next.delete(tokenStart)) next.add(tokenStart);
      return next;
    });
  };

  const lookUpChosen = () => {
    if (chosen.size === 0) return;
    const words = tokenized.tokens.filter((t) => chosen.has(t.start));
    setLookedUp((prev) => {
      const next = new Map(prev);
      for (const t of words) next.set(t.start, t.text);
      return next;
    });
    setChosen(new Set());
    onLookUp(markChosen(tokenized, chosen));
  };

  const lookUpWhole = () => {
    if (wholeDone) return;
    setWholeDone(true);
    onLookUp(passage);
  };

  const isSentence = tokenized.tokens.length > 1;
  const word = passage;
  const wordAt = sentence.indexOf(word);
  const count = chosen.size;

  return (
    <div className="px-3 py-2 border-b border-border flex-shrink-0 max-h-[45%] overflow-y-auto space-y-2">
      {!started && (
        <div className="flex items-center justify-between gap-2">
          <p className="text-sm">{passage}</p>
          <Button size="sm" onClick={() => onLookUp(passage)}>
            Look up <span className="ml-1 font-normal opacity-80">· 1 AI call</span>
          </Button>
        </div>
      )}
      {isSentence && (
        <>
          <p className="text-xs text-muted-foreground">
            Tap the words you want, then look them up together with their sentence
          </p>
          <SentenceView
            passage={passage}
            tokenized={tokenized}
            activeTokenStart={null}
            chosenTokenStarts={chosen}
            onTokenTap={onTokenTap}
            translationMode="off"
            translations={null}
            isTranslating={false}
            unknownSurfaceSet={null}
            marks={marks}
          />
          <div className="flex flex-wrap gap-2">
            <Button size="sm" disabled={count === 0} onClick={lookUpChosen}>
              {count > 1 ? `Look up ${count} words` : 'Look up word'}
              <span className="ml-1 font-normal opacity-80">· 1 AI call</span>
            </Button>
            {!wholeDone && (
              <Button size="sm" variant="outline" onClick={lookUpWhole}>
                Whole sentence <span className="ml-1 font-normal opacity-80">· 1 AI call</span>
              </Button>
            )}
          </div>
        </>
      )}
      {started && !isSentence && (
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (wordAt >= 0) onLookUp(markWord(sentence, wordAt, word));
          }}
        >
          <Input
            value={sentence}
            onChange={(e) => setSentence(e.target.value)}
            placeholder="Its sentence"
            aria-label="The sentence the word came from"
          />
          <Button type="submit" size="sm" disabled={wordAt < 0}>
            With sentence <span className="ml-1 font-normal opacity-80">· 1 AI call</span>
          </Button>
        </form>
      )}
    </div>
  );
}
