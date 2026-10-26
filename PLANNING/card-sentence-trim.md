# Trim long example sentences for cards

Status: **built (2026-10-26), needs Ian's phone try-out.** High priority (Ian, 2026-10-26).

## Done (server)

- `focused-words` (Reader taps, chat with highlighted words) returns `shortenedSentence` +
  `shortenedTranslation` per card. Code decides "long": more than 12 words
  (`prompt_builder.SHORTEN_MIN_WORDS`); only then does the user message ask for it, so the
  system prompt stays identical (cacheable) and short sentences cost nothing extra.
- `card_extraction._shortened` drops a shortened sentence without the bolded word or not
  shorter than the original; `build_card_previews` applies `spellingCorrection` to it too.
- Tried on 4 long sentences from the B2 story "পুরোনো চাবির রহস্য" (17-24 words) + an 11-word
  control. All four shortened well, e.g. "তার মনে ছেলেবেলার এক গোপন **স্মৃতি** জেগে উঠল।" (A secret
  childhood memory awoke in his mind.); the control was left alone. Output tokens rose ~30-50
  per lookup (~$0.0002).

## Done (UI, 2026-10-26)

- CardPreview: when a card has a shortened sentence, two labeled boxes, "Original (from the
  text)" first (it matches what was just read) then "Shortened"; the chosen one says "On card",
  the other "Use this". Shortened is the default (Ian generally wants it on the card). Vocab,
  cloze and MC cloze notes all use the chosen sentence and its translation.
- "Shorten again" (re-make; or "Shorten" under a 7+ word sentence the server left alone):
  `POST /api/chat/shorten` with its own prompt (`shorten-sentence.json`), the previous attempt
  (so the new one differs) and an optional hint. One paid call per tap (~$0.001, shown on the
  button), never retried. Tried once: the স্মৃতি sentence re-made to "চাবিটি দেখে তার
  ছেলেবেলার **স্মৃতি** জেগে উঠল।" (keeps the key).
- Ian's first try-out: shortened-first and a thin divider were unclear, hence the boxes. Two
  cards to swipe between (Ian's idea) is still open if the boxes don't work on the phone.

## Remaining

- Ian's phone try-out of the boxes and Shorten again.
- Hand edit of the sentence.
- Other flows that pass a long source sentence (photo/PDF extraction) do not shorten yet.

## Problem

A sentence taken from a text (a Reader passage, a generated story, a page photo) is often a
good example for the word but too long for a flashcard, e.g. from a story:

> There was no mark on the key, but seeing it awakened a secret childhood memory in his mind.

The card needs a shorter version **in the target language** (Bangla), not in English, that
still makes sense on its own and recalls the original context, with the target word in it.

## Wanted

1. **Automatic (preferred):** the definition/lookup call that already builds the card from a
   sentence in context also returns a trimmed sentence when the original is long. No extra
   paid call: add an optional field to the existing JSON (e.g. `trimmedSentence` alongside
   `exampleSentence`), with prompt rules: keep the target word (bolded), keep it grammatical
   and natural, keep enough of the context to recall the scene, aim for the existing
   example-sentence length (5-8 words), never invent content. Only when the original is over
   a threshold (say 10-12 words); otherwise omit.
2. **Manual:** in `CardPreview`, the sentence is editable or trimmable before adding (pick the
   original, the trimmed one, or edit by hand). Its translation must follow: the trimmed
   sentence needs its own translation (from the same call), or the card's English is wrong.

## Budget for experiments

Ian allows **up to $0.20 of AI calls** in total (5 cents, raised by 15 cents on 2026-10-26
after the caching work; cheaper models are fine for bulk tests) for experimenting with the shortener (prompt
wording, thresholds, comparing models). Route every experiment through `services/gateway.py`
so it shows in Usage (ad-hoc scripts calling OpenRouter directly are not counted; see
next-steps "Cost-tracking gap"), and check `/api/usage/series` before and after to stay
under the cap. Real Bangla sentences from the story library or a Reader passage make good
test input.

## UI requirements (Ian)

- **Clear, user-friendly signal** when a card's sentence has been shortened, and when it has
  not: the user should never wonder whether the card text is the original.
- **The whole original sentence stays visible** next to the shortened one, so the user can
  read and understand the real context before adding the card (the card itself gets the
  short one).
- **Ian's suggestion (2026-10-26): two card versions side by side.** When the sentence was
  shortened (or, sometimes, lengthened for context), show two cards: the original and the
  edited one. On a phone, swipe between them (like the Reader's Side mode pager); on desktop,
  show them next to each other or stacked. The visible/selected one is what gets added.
- The user picks which goes on the card (shortened, original, or a hand edit); the choice
  must be obvious at a glance. Design it for the phone first (CardPreview in the Reader's
  bottom sheet) and follow `client/DOCS/interaction-guidelines.md` (no layout shift, one
  name per thing).

## Notes for whoever builds it

- Prompts live in `shared/prompts/*.json`; builders in `services/prompt_builder.py`; card
  JSON validation in `services/card_extraction.py` (`validate_card_responses`,
  `build_card_previews`). Types in `shared/types.ts`, docs in `shared/DOCS/types-reference.md`
  and `DOCS/api-contract.md`.
- Which flows pass a source sentence today: Reader lookups (`useReaderLookup`, context
  sentence), chat with a pasted sentence, photo/PDF extraction. Check each passes it.
- Cost: must stay one call per tap (Cost Safety in CLAUDE.md). A separate "Shorten" button
  would be a second paid call and must show its cost.
- Cloze cards built from the sentence must use the chosen (trimmed or full) sentence.
