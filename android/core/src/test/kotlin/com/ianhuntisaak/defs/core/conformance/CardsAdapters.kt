package com.ianhuntisaak.defs.core.conformance

import com.ianhuntisaak.defs.core.anki.CardType
import com.ianhuntisaak.defs.core.anki.Distractor
import com.ianhuntisaak.defs.core.anki.NoteContent
import com.ianhuntisaak.defs.core.anki.NoteField
import com.ianhuntisaak.defs.core.anki.NoteInfo
import com.ianhuntisaak.defs.core.anki.NoteTypeCatalog
import com.ianhuntisaak.defs.core.anki.VocabTemplates
import com.ianhuntisaak.defs.core.anki.cardFields
import com.ianhuntisaak.defs.core.anki.clozeText
import com.ianhuntisaak.defs.core.anki.embedAudioFields
import com.ianhuntisaak.defs.core.anki.toAnkiLocale
import com.ianhuntisaak.defs.core.anki.templateVersion
import com.ianhuntisaak.defs.core.cards.CardPreview
import com.ianhuntisaak.defs.core.cards.CardValidation
import com.ianhuntisaak.defs.core.cards.Finding
import com.ianhuntisaak.defs.core.cards.ModelJson
import com.ianhuntisaak.defs.core.cards.Shortening
import com.ianhuntisaak.defs.core.cards.SpellingCandidate
import com.ianhuntisaak.defs.core.cards.TextbookPair
import com.ianhuntisaak.defs.core.cards.ValidatedCard
import com.ianhuntisaak.defs.core.cards.applySpellingCorrection
import com.ianhuntisaak.defs.core.cards.buildCardPreviews
import com.ianhuntisaak.defs.core.cards.parseModelJson
import com.ianhuntisaak.defs.core.cards.splitNotFound
import com.ianhuntisaak.defs.core.cards.usableShortening
import com.ianhuntisaak.defs.core.cards.validateCardResponses
import com.ianhuntisaak.defs.core.cards.withTextbookDefinitions
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import java.io.File

// Fixture adapters for card extraction, model-reply JSON and note types: the JSON-dict side of
// each typed port. Errors the ports return as sealed results are raised here, so
// `Registry.run` maps them to `value_error`.

private val previewJson = Json { explicitNulls = false }

private val noteTypes: NoteTypeCatalog by lazy {
    NoteTypeCatalog.parse(File(System.getProperty("defs.sharedDir"), "data/note-types.json").readText())
}

/** The functions of this file, merged into `Registry.functions`. */
val cardFunctions: Map<String, (JsonElement) -> JsonElement> = mapOf(
    "_utils.parse_json_response" to { i ->
        when (val parsed = parseModelJson(i.str("raw"))) {
            is ModelJson.Valid -> parsed.value
            is ModelJson.Malformed -> throw IllegalArgumentException(parsed.reason)
        }
    },
    "card_extraction.validate_card_responses" to { i ->
        when (val result = validateCardResponses(i.field("parsed"))) {
            is CardValidation.Valid -> JsonArray(result.cards.map { it.toJson() })
            is CardValidation.Rejected -> throw IllegalArgumentException(result.reason)
        }
    },
    "card_extraction.usable_shortening" to { i ->
        usableShortening(i.field("item").jsonObject, i.str("full"))
            ?.let { buildJsonArray { add(JsonPrimitive(it.sentence)); add(JsonPrimitive(it.translation)) } }
            ?: JsonNull
    },
    "card_extraction.split_not_found" to { i ->
        val split = i.cards().splitNotFound(i.field("inputs").jsonArray.map { it.jsonPrimitive.content }, i.field("englishInput").jsonPrimitive.boolean)
        buildJsonObject {
            put("found", JsonArray(split.found.map { it.toEchoJson() }))
            put("notices", previewJson.encodeToJsonElement(kotlinx.serialization.builtins.ListSerializer(com.ianhuntisaak.defs.core.cards.NotFoundNotice.serializer()), split.notices))
        }
    },
    "card_extraction.inject_textbook_definitions" to { i ->
        val pairs = i.field("pairs").jsonArray.map { TextbookPair(it.str("word"), it.jsonObject["definition"]?.jsonPrimitive?.content.orEmpty()) }
        JsonArray(i.cards().withTextbookDefinitions(pairs).map { it.toEchoJson() })
    },
    "card_extraction.apply_spelling_correction" to { i -> JsonPrimitive(applySpellingCorrection(i.str("sentence"), i.str("correction"))) },
    "card_extraction.build_card_previews" to { i ->
        val existing = i.field("ankiResults").jsonObject.mapValues { (_, note) -> note.takeIf { it !is JsonNull }?.toNoteInfo() }
        previewJson.encodeToJsonElement(
            kotlinx.serialization.builtins.ListSerializer(CardPreview.serializer()),
            buildCardPreviews(i.cards(), existing),
        )
    },
    "note_types.locale_for_anki" to { i -> JsonPrimitive(i.str("locale").toAnkiLocale()) },
    "note_types.extract_template_version" to { i -> templateVersion(i.str("text"))?.let { JsonPrimitive(it) } ?: JsonNull },
    "note_types.cloze_text" to { i ->
        JsonPrimitive(clozeText(i.str("word"), i.str("example"), i.field("singleCard", default = false).jsonPrimitive.boolean))
    },
    "note_types.build_card_fields" to { i ->
        val content = NoteContent(i.str("word"), i.str("definition"), i.str("nativeDefinition"), i.str("example"), i.str("translation"))
        val templates = i.jsonObject["vocabTemplates"]?.jsonObject?.let { t ->
            VocabTemplates(
                recognition = t["recognition"]?.jsonPrimitive?.boolean ?: true,
                production = t["production"]?.jsonPrimitive?.boolean ?: false,
                listening = t["listening"]?.jsonPrimitive?.boolean ?: true,
            )
        } ?: VocabTemplates()
        val distractors = i.jsonObject["distractors"]?.jsonArray.orEmpty().map { Distractor(it.str("word"), it.jsonObject["definition"]?.jsonPrimitive?.content.orEmpty()) }
        content.cardFields(i.cardType(), templates, distractors).toJson()
    },
    "note_types.embed_audio_fields" to { i ->
        val audio = i.field("audio").jsonObject.mapValues { it.value.jsonPrimitive.content }
        val spoken = mutableListOf<String>()
        val fields = runBlocking {
            embedAudioFields(i.fieldStrings("fields"), i.cardType(), i.str("word"), i.str("example")) { text ->
                spoken += text
                audio[text]
            }
        }
        buildJsonObject {
            put("fields", fields.toJson())
            put("ttsCalls", JsonArray(spoken.map(::JsonPrimitive)))
        }
    },
    "note_types.render_note_type" to { i ->
        val code = i.str("language")
        val language = LanguageDefinition(code = code, name = code, preamble = "", lemmatizationRules = "", spellingRules = "", colloquialRules = "")
        val rendered = noteTypes.render(i.cardType(), language, i.str("prefix"), i.str("ttsLocale"))
        buildJsonObject {
            put("modelName", JsonPrimitive(rendered.modelName))
            put("version", JsonPrimitive(rendered.version))
            put("fields", JsonArray(rendered.fields.map(::JsonPrimitive)))
            put("css", JsonPrimitive(rendered.css))
            put("isCloze", JsonPrimitive(rendered.isCloze))
            put(
                "templates",
                JsonArray(
                    rendered.templates.map { (name, template) ->
                        buildJsonObject {
                            put("Name", JsonPrimitive(name))
                            put("Front", JsonPrimitive(template.front))
                            put("Back", JsonPrimitive(template.back))
                        }
                    },
                ),
            )
        }
    },
)

private fun JsonElement.field(key: String): JsonElement = jsonObject.getValue(key)

private fun JsonElement.field(key: String, default: Boolean): JsonElement = jsonObject[key] ?: JsonPrimitive(default)

private fun JsonElement.str(key: String): String = field(key).jsonPrimitive.content

private fun JsonElement.cardType(): CardType = Json.decodeFromString(CardType.serializer(), "\"${str("cardType")}\"")

private fun JsonElement.fieldStrings(key: String): Map<String, String> = field(key).jsonObject.mapValues { it.value.jsonPrimitive.content }

private fun Map<String, String>.toJson(): JsonObject = JsonObject(mapValues { JsonPrimitive(it.value) })

private fun JsonElement.cards(): List<ValidatedCard> = field("cards").jsonArray.map { it.toCard() }

/** A card of the fixture's partial JSON shape (absent texts are empty). */
private fun JsonElement.toCard(): ValidatedCard {
    fun text(key: String) = jsonObject[key]?.jsonPrimitive?.content.orEmpty()
    val candidates = jsonObject["spellingCandidates"]?.jsonArray.orEmpty().map { SpellingCandidate(it.str("word"), it.str("meaning")) }
    val notFound = jsonObject["meaningFound"]?.jsonPrimitive?.boolean == false
    return ValidatedCard(
        word = text("word"),
        definition = text("definition"),
        nativeDefinition = text("nativeDefinition"),
        exampleSentence = text("exampleSentence"),
        sentenceTranslation = text("sentenceTranslation"),
        finding = when {
            notFound && candidates.isNotEmpty() -> Finding.Misspelled(text("misspelledWord"), candidates)
            notFound -> Finding.NotFound
            else -> Finding.Found
        },
        spellingCorrection = text("spellingCorrection").ifEmpty { null },
        shortening = text("shortenedSentence").takeIf { it.isNotEmpty() }?.let { Shortening(it, text("shortenedTranslation")) },
    )
}

/** The reply-shaped dict of `validate_card_responses`: the five texts always, flags only when set. */
private fun ValidatedCard.toJson(): JsonObject = buildJsonObject {
    put("word", JsonPrimitive(word))
    put("definition", JsonPrimitive(definition))
    put("nativeDefinition", JsonPrimitive(nativeDefinition))
    put("exampleSentence", JsonPrimitive(exampleSentence))
    put("sentenceTranslation", JsonPrimitive(sentenceTranslation))
    if (finding != Finding.Found) put("meaningFound", JsonPrimitive(false))
    if (finding is Finding.Misspelled) {
        put("spellingCandidates", JsonArray(finding.candidates.map { buildJsonObject { put("word", JsonPrimitive(it.word)); put("meaning", JsonPrimitive(it.meaning)) } }))
        put("misspelledWord", JsonPrimitive(finding.misspelledWord))
    }
    spellingCorrection?.let { put("spellingCorrection", JsonPrimitive(it)) }
    shortening?.let {
        put("shortenedSentence", JsonPrimitive(it.sentence))
        put("shortenedTranslation", JsonPrimitive(it.translation))
    }
}

/** A card echoed back the way fixtures wrote it: empty texts are left out. */
private fun ValidatedCard.toEchoJson(): JsonObject = JsonObject(toJson().filterValues { it != JsonPrimitive("") })

private fun JsonElement.toNoteInfo(): NoteInfo = NoteInfo(
    noteId = field("noteId").jsonPrimitive.content.toLong(),
    modelName = str("modelName"),
    tags = field("tags").jsonArray.map { it.jsonPrimitive.content },
    fields = field("fields").jsonObject.mapValues { (_, f) -> NoteField(f.str("value"), f.field("order").jsonPrimitive.int) },
)
