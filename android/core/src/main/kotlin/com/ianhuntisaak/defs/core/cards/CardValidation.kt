package com.ianhuntisaak.defs.core.cards

import com.ianhuntisaak.defs.core.text.stringOrNull
import com.ianhuntisaak.defs.core.text.trimSpace
import com.ianhuntisaak.defs.core.text.wordCount
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull

/** The outcome of validating a model's card reply. */
sealed interface CardValidation {
    data class Valid(val cards: List<ValidatedCard>) : CardValidation

    /** The reply cannot yield cards; [reason] names the first bad item. */
    data class Rejected(val reason: String) : CardValidation
}

private const val MAX_SPELLING_CANDIDATES = 3

/**
 * Coerces a parsed reply (one object or a list of them) into cards, reading a text field only when it is a JSON
 * string (anything else reads as absent). Matches `card_extraction.validate_card_responses`, which raises where
 * this returns [CardValidation.Rejected].
 */
fun validateCardResponses(parsed: JsonElement): CardValidation {
    val items = if (parsed is JsonArray) parsed else listOf(parsed)
    val cards = items.mapIndexed { index, item ->
        if (item !is JsonObject) return CardValidation.Rejected("Card $index: expected object, got ${item.jsonTypeName}")
        validatedCard(item) ?: return CardValidation.Rejected("Card $index: missing \"word\" field")
    }
    return CardValidation.Valid(cards)
}

/** Null when the card is a found one without a word. */
private fun validatedCard(item: JsonObject): ValidatedCard? {
    val word = (item.text("word")).trimSpace()
    val candidates = spellingCandidates(item["spellingCandidates"])
    // Only an explicit false means "not found"; a model may omit or null the key.
    val meaningFound = (item["meaningFound"] as? JsonPrimitive)?.takeIf { !it.isString }?.booleanOrNull != false
    val finding = when {
        candidates.isNotEmpty() -> Finding.Misspelled(misspelledWord(item, word), candidates)
        !meaningFound -> Finding.NotFound
        else -> Finding.Found
    }
    if (word.isEmpty() && finding == Finding.Found) return null
    val example = item.text("exampleSentence")
    return ValidatedCard(
        word = word,
        definition = item.text("definition"),
        nativeDefinition = item.text("nativeDefinition"),
        exampleSentence = example,
        sentenceTranslation = item.text("sentenceTranslation"),
        finding = finding,
        spellingCorrection = item.text("spellingCorrection").ifEmpty { null },
        shortening = usableShortening(item, example),
    )
}

private fun misspelledWord(item: JsonObject, word: String): String {
    return (item.text("misspelledWord").ifEmpty { word }).trimSpace()
}

/**
 * The model's `spellingCandidates`, at most three distinct words. Fewer than two usable ones means
 * the model was not actually unsure, so the result is empty.
 */
private fun spellingCandidates(raw: JsonElement?): List<SpellingCandidate> {
    if (raw !is JsonArray) return emptyList()
    val seen = LinkedHashMap<String, SpellingCandidate>()
    for (entry in raw.filterIsInstance<JsonObject>()) {
        val word = (entry.text("word")).trimSpace()
        if (word.isNotEmpty()) seen.putIfAbsent(word, SpellingCandidate(word, (entry.text("meaning")).trimSpace()))
    }
    return if (seen.size >= 2) seen.values.take(MAX_SPELLING_CANDIDATES) else emptyList()
}

/**
 * The model's shortened sentence and translation when usable: both present, the sentence still
 * bolds the word, and it has fewer words than [full]. Matches `card_extraction.usable_shortening`.
 */
internal fun usableShortening(item: JsonObject, full: String): Shortening? {
    val sentence = (item.text("shortenedSentence")).trimSpace()
    val translation = (item.text("shortenedTranslation")).trimSpace()
    if (sentence.isEmpty() || translation.isEmpty() || "**" !in sentence) return null
    return if (sentence.wordCount() < full.wordCount()) Shortening(sentence, translation) else null
}

/** A text field of a reply: its string, or empty when absent or not a string. */
private fun JsonObject.text(key: String): String = this[key].stringOrNull().orEmpty()

private val JsonElement.jsonTypeName: String
    get() = when {
        this is JsonObject -> "object"
        this is JsonArray -> "array"
        this is JsonNull -> "null"
        else -> with(this as JsonPrimitive) {
            when {
                isString -> "string"
                booleanOrNull != null -> "boolean"
                else -> "number"
            }
        }
    }
