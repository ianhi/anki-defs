package com.ianhuntisaak.defs.core.conformance

import com.ianhuntisaak.defs.core.text.rootDeck
import com.ianhuntisaak.defs.core.anki.KnownWords
import com.ianhuntisaak.defs.core.anki.NoteField
import com.ianhuntisaak.defs.core.anki.NoteInfo
import com.ianhuntisaak.defs.core.anki.SENTENCE_FORM_MIN_NOTES
import com.ianhuntisaak.defs.core.anki.decksScope
import com.ianhuntisaak.defs.core.anki.deckScope
import com.ianhuntisaak.defs.core.anki.escapeSearchTerm
import com.ianhuntisaak.defs.core.anki.fieldText
import com.ianhuntisaak.defs.core.anki.headword
import com.ianhuntisaak.defs.core.anki.headwordFields
import com.ianhuntisaak.defs.core.anki.isDefinitionField
import com.ianhuntisaak.defs.core.anki.knownQuery
import com.ianhuntisaak.defs.core.anki.knownVocabulary
import com.ianhuntisaak.defs.core.anki.orderedUniqueHeadwords
import com.ianhuntisaak.defs.core.anki.sentenceForms
import com.ianhuntisaak.defs.core.anki.studiedWords
import com.ianhuntisaak.defs.core.anki.tokenize
import com.ianhuntisaak.defs.core.anki.wordSearchQuery
import com.ianhuntisaak.defs.core.anki.wordsSearchQuery
import com.ianhuntisaak.defs.core.text.CodePointOrder
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.longOrNull

/** Fixture adapters for `headwords.*`, except `normalize_word` (in `Registry`). */
object HeadwordsFixtures {
    val functions: Map<String, (JsonElement) -> JsonElement> = mapOf(
        "headwords.is_definition_field" to { i -> JsonPrimitive(isDefinitionField(i.text("name"))) },
        "headwords.get_root_deck" to { i -> JsonPrimitive(rootDeck(i.text("deck"))) },
        "headwords.escape_search_term" to { i -> JsonPrimitive(escapeSearchTerm(i.text("text"))) },
        "headwords.deck_scope" to { i -> JsonPrimitive(deckScope(i.text("deck"))) },
        "headwords.decks_scope" to { i -> JsonPrimitive(decksScope(i.texts("decks"))) },
        "headwords.known_query" to { i ->
            JsonPrimitive(knownQuery(i.texts("decks"), i.jsonObject.getValue("recentOnly").jsonPrimitive.booleanOrNull!!))
        },
        "headwords.headword_fields" to { i -> strings(headwordFields(i.texts("rootDecks"))) },
        "headwords.headword" to { i ->
            i.jsonObject.getValue("note").note().headword(i.texts("rootDecks"))?.let(::JsonPrimitive) ?: JsonNull
        },
        "headwords.word_search_query" to { i -> JsonPrimitive(wordSearchQuery(i.text("word"), i.texts("rootDecks"))) },
        "headwords.words_search_query" to { i -> JsonPrimitive(wordsSearchQuery(i.texts("words"), i.texts("rootDecks"))) },
        "headwords.ordered_unique_headwords" to { i -> strings(orderedUniqueHeadwords(i.notes(), i.texts("rootDecks"))) },
        "headwords.field_text" to { i -> JsonPrimitive(fieldText(i.text("value"))) },
        "headwords.tokenize" to { i -> strings(tokenize(i.text("text"))) },
        "headwords.sentence_forms" to { i ->
            val o = i.jsonObject
            strings(
                sentenceForms(
                    i.notes(),
                    minNotes = o["minNotes"]?.jsonPrimitive?.intOrNull ?: SENTENCE_FORM_MIN_NOTES,
                    skipAscii = o["skipAscii"]?.jsonPrimitive?.booleanOrNull ?: false,
                ),
            )
        },
        "headwords.known_vocabulary" to { i ->
            val known = knownVocabulary(i.notes(), i.texts("rootDecks"), i.jsonObject.getValue("skipAscii").jsonPrimitive.booleanOrNull!!)
            JsonObject(mapOf("headwords" to strings(known.headwords), "forms" to strings(known.forms)))
        },
        "headwords.studied_words" to { i ->
            val words = KnownWords(i.texts("headwords"), i.texts("forms")).studiedWords()
            strings(words.sortedWith(CodePointOrder))
        },
    )

    private fun strings(values: List<String>): JsonElement = JsonArray(values.map(::JsonPrimitive))

    private fun JsonElement.text(key: String): String = jsonObject.getValue(key).jsonPrimitive.content

    private fun JsonElement.texts(key: String): List<String> = jsonObject.getValue(key).jsonArray.map { it.jsonPrimitive.content }

    /**
     * A fixture note, which may omit everything but `fields` (Python reads it as a dict). A field that
     * is not an object has no value and is dropped: a typed note cannot hold one.
     */
    private fun JsonElement.note(): NoteInfo {
        val o = jsonObject
        return NoteInfo(
            noteId = o["noteId"]?.jsonPrimitive?.longOrNull ?: 0,
            modelName = o["modelName"]?.jsonPrimitive?.content.orEmpty(),
            tags = o["tags"]?.jsonArray?.map { it.jsonPrimitive.content }.orEmpty(),
            fields = o["fields"]?.jsonObject.orEmpty().mapNotNull { (name, field) ->
                (field as? JsonObject)?.let { name to NoteField(it["value"]?.jsonPrimitive?.content.orEmpty(), it["order"]?.jsonPrimitive?.intOrNull ?: 0) }
            }.toMap(),
        )
    }

    /** The case's notes; a null entry (Python's `None`) has no counterpart in typed Kotlin and is dropped. */
    private fun JsonElement.notes(): List<NoteInfo> =
        jsonObject.getValue("notes").jsonArray.filter { it !is JsonNull }.map { it.note() }
}
