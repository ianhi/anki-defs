# Where cards go: a Chat deck and a Reader deck per language

Status: **built** (2026-11-14), needs QA on a phone and with real Anki.

## Decided (Ian, 2026-11-14)

- A Text never has a deck; it has a language. Decks only decide where new cards go.
- Each language in Settings, Languages has two deck settings:
  - **Chat deck**: cards made in Chat.
  - **Reader deck**: every card made in the Reader, whatever the source (tapped word, photo
    word list, photo exercises, PDF cards, story). Unset = the Chat deck.
    Both may be the same deck; one deck per language is fine. Ian sets both to `Immersion`.
- **Tags, not extra decks.** Reader cards get `reader` plus one tag for their Text, e.g.
  `text::shibu-ar-rakkhosher-katha` (slug of the title).
- **Known words come from every deck of the language** (`deckLanguages`), not only the
  top-level deck of the current one, so cards studied in Immersion count as known in the Reader.

## What was built, and the decisions made

- **Settings.** `languages[].chatDeck` and `languages[].readerDeck` (strings, unset = none).
  `defaultDeck` (and the `DEFAULT_DECK` env var) is gone; the new top-level `activeLanguage`
  holds the header's choice. Saving a Chat/Reader deck also maps that deck to the language in
  `deckLanguages` (an existing mapping wins), so its words count as known.
- **Migration** (schema v3, `settings_migration.migrate_settings_v3`, both backends, backup
  `pre-settings-v3-*` first). Per language: Chat deck = the old default deck if it maps to the
  language, else the first deck mapped to it; Reader deck unset; `activeLanguage` = the old
  default deck's language; `defaultDeck` dropped.
- **Header.** The deck selector is now a language selector (`HeaderLanguageSelector`): it sets
  `activeLanguage`. Chat uses that language's Chat deck. The deck-language prompt is gone;
  mapping a deck to a language happens by choosing it as a Chat/Reader deck, or in the
  existing "Deck languages" list in Settings.
- **Where a card goes** (`hooks/useCardDestination.ts`): Chat = Chat deck of the active
  language, no tags. Reader = Reader deck (else Chat deck) of the open Text's language
  (`Text.language`; the active language when no Text is open), tags `reader` and
  `text::<slug>`. A new Text is created with a `language` code (not a deck).
- **Tag format** (`lib/cardDestination.ts`): letters, combining marks (Bangla vowel signs),
  digits and ZWJ/ZWNJ kept in their own script and lowercased; every other run (spaces,
  punctuation, `::`) becomes one `-`; at most 60 characters. `Shibu ar Rakkhosher Kotha!` ->
  `text::shibu-ar-rakkhosher-kotha`; `শিবু আর রাক্ষসের কথা!` -> `text::শিবু-আর-রাক্ষসের-কথা`.
  Anki tags split on whitespace and `::`, which is why neither survives.
- **Source tags folded in.** The PDF `pdf:<file>` source tag and its input are removed: the PDF's
  Text title gives the `text::` tag. Photo word lists and exercises have no Text, so they carry
  only `reader` (plus the free "tag" box they already had, and `photo-cloze` for exercises).
- **Known words are keyed by language.** `language_resolver.language_root_decks(deck)` = the
  top-level decks of every deck mapped to the deck's language. `AnkiEngine.known_words`,
  `search_word` (duplicate check) and `WordCache.cached_words` / `studied_words` use that set
  (the studied set is cached per language; the word cache and lemma index stay per top-level
  deck, refreshed in a loop). The free/paid split is unchanged: only `refresh_for` may start the
  paid lemma-index build, still gated per top-level deck. A deck mapped only as a subdeck
  (`Bangla::Immersion`) contributes its whole top-level deck, as before.

## Left open

- Photo word lists and exercises have no Text to name; if Ian wants a tag there, the photo
  would have to become a Text first.
- A language with no Chat deck set gives an empty deck: Reader screens that need a deck stay
  disabled and the server falls back to the primary language's Chat deck. Choose one in
  Settings, Languages.
