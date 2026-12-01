package com.ianhuntisaak.defs

import android.net.Uri

/** AnkiDroid's ContentProvider API (`com.ichi2.anki.FlashCardsContract`), the parts we use. */
object AnkiDroidContract {
    const val PACKAGE = "com.ichi2.anki"
    const val AUTHORITY = "com.ichi2.anki.flashcards"
    const val READ_WRITE_PERMISSION = "com.ichi2.anki.permission.READ_WRITE_DATABASE"

    /** Separates fields in `flds` and field names in `field_names`. */
    const val FIELD_SEPARATOR = '\u001f'

    object Note {
        val CONTENT_URI: Uri = Uri.parse("content://$AUTHORITY/notes")
        val CONTENT_URI_V2: Uri = Uri.parse("content://$AUTHORITY/notes_v2")
        const val ID = "_id"
        const val MID = "mid"
        const val FLDS = "flds"
        const val TAGS = "tags"
    }

    object Deck {
        val CONTENT_URI: Uri = Uri.parse("content://$AUTHORITY/decks")
        const val DECK_NAME = "deck_name"
        const val DECK_ID = "deck_id"
    }

    object Model {
        val CONTENT_URI: Uri = Uri.parse("content://$AUTHORITY/models")
        const val ID = "_id"
        const val NAME = "name"
        const val FIELD_NAMES = "field_names"
        const val NUM_CARDS = "num_cards"
        const val CSS = "css"
        const val TYPE = "type"
    }
}
