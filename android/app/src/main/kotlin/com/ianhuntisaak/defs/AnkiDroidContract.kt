package com.ianhuntisaak.defs

import android.content.ContentUris
import android.content.Context
import android.content.pm.PackageManager
import android.net.Uri

/** AnkiDroid's ContentProvider API (`com.ichi2.anki.FlashCardsContract`), the parts we use. */
object AnkiDroidContract {
    const val PACKAGE = "com.ichi2.anki"
    const val AUTHORITY = "com.ichi2.anki.flashcards"
    const val READ_WRITE_PERMISSION = "com.ichi2.anki.permission.READ_WRITE_DATABASE"

    /** Whether AnkiDroid is installed (its provider resolves). */
    fun isInstalled(context: Context): Boolean = context.packageManager.resolveContentProvider(AUTHORITY, 0) != null

    /** Whether this app holds AnkiDroid's database permission. */
    fun hasPermission(context: Context): Boolean =
        context.checkSelfPermission(READ_WRITE_PERMISSION) == PackageManager.PERMISSION_GRANTED

    /** Separates fields in `flds` and field names in `field_names`. */
    const val FIELD_SEPARATOR = '\u001f'

    /** Activity action that makes AnkiDroid start a sync (`IntentHandler`). */
    const val ACTION_DO_SYNC = "com.ichi2.anki.DO_SYNC"

    object Note {
        val CONTENT_URI: Uri = Uri.parse("content://$AUTHORITY/notes")
        val CONTENT_URI_V2: Uri = Uri.parse("content://$AUTHORITY/notes_v2")
        const val ID = "_id"
        const val MID = "mid"
        const val FLDS = "flds"
        const val TAGS = "tags"
    }

    /** `notes/<id>`, and below it `cards` and `cards/<ord>`. */
    fun noteUri(noteId: Long): Uri = ContentUris.withAppendedId(Note.CONTENT_URI, noteId)

    object Card {
        const val ORDINAL = "ord"
        const val DECK_ID = "deck_id"

        fun uri(noteId: Long): Uri = Uri.withAppendedPath(noteUri(noteId), "cards")
        fun uri(noteId: Long, ordinal: Int): Uri = Uri.withAppendedPath(uri(noteId), ordinal.toString())
    }

    object Media {
        val CONTENT_URI: Uri = Uri.parse("content://$AUTHORITY/media")
        const val FILE_URI = "file_uri"
        const val PREFERRED_NAME = "preferred_name"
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

        /** `models/<id>/templates`: one row per card template, in Anki's order. */
        fun uri(modelId: Long): Uri = ContentUris.withAppendedId(CONTENT_URI, modelId)

        fun fieldsUri(modelId: Long): Uri = Uri.withAppendedPath(uri(modelId), "fields")

        fun templatesUri(modelId: Long): Uri = Uri.withAppendedPath(uri(modelId), "templates")

        fun templateUri(modelId: Long, ordinal: Int): Uri = Uri.withAppendedPath(templatesUri(modelId), ordinal.toString())

        /** `type` value of a cloze note type (0 is a standard one). */
        const val TYPE_CLOZE = 1
    }

    object Field {
        const val NAME = "field_name"
    }

    object Template {
        const val ORDINAL = "ord"
        const val NAME = "card_template_name"
        const val QUESTION_FORMAT = "question_format"
        const val ANSWER_FORMAT = "answer_format"
    }
}
