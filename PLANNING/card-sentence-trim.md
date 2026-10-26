# Trim long example sentences for cards

Status: **idea, not started** (Ian, 2026-10-26). High priority.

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
