import { Button } from './ui/Button';
import { X } from 'lucide-react';
import { ankiConnectionHint, usePlatform } from '@/hooks/useAnki';

interface HelpPageProps {
  onClose: () => void;
}

export function HelpPage({ onClose }: HelpPageProps) {
  const platform = usePlatform();
  return (
    <div className="fixed inset-0 z-50 bg-card overflow-y-auto">
      <div className="max-w-4xl mx-auto px-4 py-6 sm:px-8 sm:py-10">
        <div className="flex items-center justify-between mb-6">
          <h1 className="text-xl font-semibold">How to use</h1>
          <Button variant="ghost" size="icon" onClick={onClose}>
            <X className="h-5 w-5" />
          </Button>
        </div>

        <div className="space-y-8 text-sm">
          {/* What this app does */}
          <section>
            <h2 className="text-base font-medium mb-2">What is this?</h2>
            <p className="text-muted-foreground">
              This app generates Anki flashcards from vocabulary words using AI. Type a word or
              paste a sentence, and it creates cards with definitions, example sentences, and
              translations — ready to add to your Anki deck.
            </p>
          </section>

          {/* Basic usage */}
          <section>
            <h2 className="text-base font-medium mb-2">Basic usage</h2>
            <div className="space-y-3 text-muted-foreground">
              <div>
                <p className="font-medium text-foreground">Single word</p>
                <p>
                  Type a word and press send. The AI generates a card with definition, Bangla
                  meaning, example sentence, and translation.
                </p>
              </div>
              <div>
                <p className="font-medium text-foreground">Sentence with highlighted words</p>
                <p>
                  Paste a sentence and highlight the words you want cards for. The AI uses the
                  sentence as context to produce more accurate definitions.
                </p>
              </div>
              <div>
                <p className="font-medium text-foreground">English to target language</p>
                <p>
                  Type in English and the AI generates cards in your target language. English input
                  is auto-detected, or you can prefix with{' '}
                  <code className="bg-muted px-1 rounded">bn:</code> to force it.
                </p>
              </div>
            </div>
          </section>

          {/* Modes */}
          <section>
            <h2 className="text-base font-medium mb-2">Modes</h2>
            <p className="text-muted-foreground mb-3">
              The switch at the top has two modes. Tap the active mode again to return to Chat.
            </p>
            <div className="space-y-3 text-muted-foreground">
              <div>
                <p className="font-medium text-foreground">Chat</p>
                <p>Look up a word or sentence. You review each card before adding it.</p>
              </div>
              <div>
                <p className="font-medium text-foreground">Reader</p>
                <p>
                  Pick a source, then read it or make cards from it. Sources: &quot;Paste
                  text&quot;, &quot;Photo&quot;, &quot;PDF&quot; and &quot;Write me a story&quot;.
                  When you read, tap the words you do not know: one card per tap. A photo can also
                  become cards from a word list or from textbook exercises. Everything you read is
                  saved in the library as a text with pages (Previous and Next move between them). A
                  PDF with text is read for free, from a chapter&apos;s first page, and can become
                  cards; a scanned PDF page costs 1 AI call, only when you tap &quot;Read page&quot;
                  or &quot;Read all&quot;, and every page is saved so you never pay twice. Back goes
                  up one level. If you leave with results that are not yet added to Anki, it asks
                  first.
                </p>
              </div>
            </div>
          </section>

          {/* How to highlight words */}
          <section>
            <h2 className="text-base font-medium mb-2">Highlighting words</h2>
            <p className="text-muted-foreground mb-3">
              When you paste a sentence, you need to tell the AI which words you want cards for.
              There are three ways to highlight:
            </p>
            <div className="space-y-2 text-muted-foreground">
              <div className="flex gap-3 items-start">
                <span className="bg-muted text-foreground px-2 py-0.5 rounded text-xs font-mono flex-shrink-0">
                  Mobile
                </span>
                <p>
                  Place your cursor on a word in the input, then tap it in the Focus bar above to
                  highlight it.
                </p>
              </div>
              <div className="flex gap-3 items-start">
                <span className="bg-muted text-foreground px-2 py-0.5 rounded text-xs font-mono flex-shrink-0">
                  Keyboard
                </span>
                <p>
                  Select text and press{' '}
                  <kbd className="bg-muted px-1.5 py-0.5 rounded border border-border text-xs">
                    Ctrl+B
                  </kbd>{' '}
                  (or{' '}
                  <kbd className="bg-muted px-1.5 py-0.5 rounded border border-border text-xs">
                    Cmd+B
                  </kbd>{' '}
                  on Mac) to wrap words in bold markers.
                </p>
              </div>
              <div className="flex gap-3 items-start">
                <span className="bg-muted text-foreground px-2 py-0.5 rounded text-xs font-mono flex-shrink-0">
                  Manual
                </span>
                <p>
                  Wrap words in double asterisks:{' '}
                  <code className="bg-muted px-1 rounded">**word**</code>
                </p>
              </div>
            </div>
          </section>

          {platform === 'android' && (
            <section>
              <h2 className="text-base font-medium mb-2">Look up text from any app</h2>
              <div className="space-y-2 text-muted-foreground">
                <p>
                  In Chrome or any other app, select the whole sentence and choose{' '}
                  <strong className="text-foreground">Defs</strong> in the selection menu (it may be
                  under ⋮). A small window shows the sentence: tap the words you want, then look
                  them up together (1 AI call) for a card each with that sentence. Or look up the
                  whole sentence (1 AI call). One selected word is looked up right away.
                </p>
                <p>
                  Android passes only the selected text, never the sentence around it, so select the
                  sentence when you want it on the card. For one selected word you can paste its
                  sentence. Back or ✕ closes the window and stops a lookup still running; a tap
                  outside the window does nothing, so a card is never lost by accident.
                </p>
                <p>Where an app has no Defs in its selection menu, use Share and pick Defs.</p>
              </div>
            </section>
          )}

          {/* Cards */}
          <section>
            <h2 className="text-base font-medium mb-2">Working with cards</h2>
            <div className="space-y-3 text-muted-foreground">
              <p>
                Each generated card shows a preview with the word, definition, example sentence, and
                translation. You can:
              </p>
              <ul className="list-disc list-inside space-y-1 ml-1">
                <li>Edit the word or definition before adding</li>
                <li>Ask the AI to re-check the dictionary form (lemmatize)</li>
                <li>Add context and re-generate if the definition is wrong</li>
                <li>Add to Anki immediately, or queue for later if Anki is offline</li>
              </ul>
            </div>
          </section>

          {/* Note types */}
          <section>
            <h2 className="text-base font-medium mb-2">Anki note types</h2>
            <p className="text-muted-foreground">
              Cards are created using the note type set in Settings &gt; Anki &gt; Default Note
              Type. The field mapping tells the app which fields in your note type correspond to
              Word, Definition, Example, etc. If your note type has different field names, configure
              the mapping in Settings.
            </p>
          </section>

          {/* AI models */}
          <section>
            <h2 className="text-base font-medium mb-2">AI models</h2>
            <div className="space-y-2 text-muted-foreground">
              <p>
                <strong className="text-foreground">OpenRouter</strong> — Aggregates multiple AI
                providers (Gemini, Gemma, DeepSeek, Claude, ...) including free models. Pick the
                text model and the vision model for photo import in Settings &gt; AI; the vision
                list only shows models that can read images. Models without known pricing show their
                cost as &quot;—&quot; and are counted as unpriced in the usage total.
              </p>
            </div>
          </section>

          {/* Troubleshooting */}
          <section>
            <h2 className="text-base font-medium mb-2">Troubleshooting</h2>
            <div className="space-y-2 text-muted-foreground">
              <p>
                <strong className="text-foreground">API key not configured</strong> — Go to Settings
                &gt; AI and enter your OpenRouter key.
              </p>
              <p>
                <strong className="text-foreground">Anki not connected</strong> —{' '}
                {ankiConnectionHint(platform)} Cards will queue and sync when Anki becomes
                available.
              </p>
              {platform === 'android' && (
                <p>
                  <strong className="text-foreground">Something went wrong</strong> — Settings &gt;
                  Debug &gt; Share debug report, then copy it or send it. Keys and tokens are
                  removed.
                </p>
              )}
              <p>
                <strong className="text-foreground">Wrong note type</strong> — Check Settings &gt;
                Anki &gt; Default Note Type and Field Mapping.
              </p>
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
