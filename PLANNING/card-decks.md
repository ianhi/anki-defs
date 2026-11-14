# Where cards go: a Chat deck and a Reader deck per language

Status: **planned** (2026-11-14), after "One data type: Text" (`PLANNING/app-modes.md`) merges.

## Decided (Ian, 2026-11-14)

- A Text never has a deck; it has a language. Decks only decide where new cards go.
- Each language in Settings → Languages has two deck settings:
  - **Chat deck**: cards made in Chat (what the header deck selector sets today).
  - **Reader deck**: every card made in the Reader, whatever the source (tapped word, photo
    word list, photo exercises, PDF cards, story). Unset = the Chat deck.
    Both may be the same deck; one deck per language is fine. Ian sets both to `Immersion`.
- **Tags, not extra decks.** Reader cards get `reader` plus one tag for their Text, e.g.
  `text::shibu-ar-rakkhosher-katha` (slug of the title). Cards from the photo and PDF flows
  keep their existing source tags only if they are not a second name for the same thing.
- **Known words come from every deck of the language** (`deckLanguages`), not only the
  top-level deck of the current one, so cards studied in Immersion count as known in the Reader.

## Open for the implementer

- How the header deck selector relates to the per-language Chat deck (likely: the selector picks
  the language's Chat deck; check `defaultDeck` users before changing it).
- The settings migration (both backends, `settings_core` startup migrations, backup first).
