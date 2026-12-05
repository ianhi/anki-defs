package com.ianhuntisaak.defs.core.text

/** What separates the levels of an Anki deck name (`Bangla::Foo::Bar`). */
const val DECK_SEPARATOR = "::"

/** The top-level deck (`Bangla::Foo::Bar` is `Bangla`). Matches `headwords.get_root_deck`. */
fun rootDeck(deck: String): String = deck.substringBefore(DECK_SEPARATOR)
