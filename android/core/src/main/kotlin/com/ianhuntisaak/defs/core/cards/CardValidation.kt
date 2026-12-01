package com.ianhuntisaak.defs.core.cards

import com.ianhuntisaak.defs.core.text.PyStr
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
    val word = PyStr.strip(item.text("word"))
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
    return PyStr.strip(item.text("misspelledWord").ifEmpty { word })
}

/**
 * The model's `spellingCandidates`, at most three distinct words. Fewer than two usable ones means
 * the model was not actually unsure, so the result is empty.
 */
private fun spellingCandidates(raw: JsonElement?): List<SpellingCandidate> {
    if (raw !is JsonArray) return emptyList()
    val seen = LinkedHashMap<String, SpellingCandidate>()
    for (entry in raw.filterIsInstance<JsonObject>()) {
        val word = PyStr.strip(entry.text("word"))
        if (word.isNotEmpty()) seen.putIfAbsent(word, SpellingCandidate(word, PyStr.strip(entry.text("meaning"))))
    }
    return if (seen.size >= 2) seen.values.take(MAX_SPELLING_CANDIDATES) else emptyList()
}

/**
 * The model's shortened sentence and translation when usable: both present, the sentence still
 * bolds the word, and it has fewer words than [full]. Matches `card_extraction.usable_shortening`.
 */
internal fun usableShortening(item: JsonObject, full: String): Shortening? {
    val sentence = PyStr.strip(item.text("shortenedSentence"))
    val translation = PyStr.strip(item.text("shortenedTranslation"))
    if (sentence.isEmpty() || translation.isEmpty() || "**" !in sentence) return null
    return if (wordCount(sentence) < wordCount(full)) Shortening(sentence, translation) else null
}

/** A text field of a reply: its string, or empty when absent or not a string. */
private fun JsonObject.text(key: String): String = (this[key] as? JsonPrimitive)?.takeIf { it.isString }?.content.orEmpty()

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

/** `len(text.split())`: runs of Python whitespace separate words. */
private fun wordCount(text: String): Int {
    var count = 0
    var inWord = false
    var i = 0
    while (i < text.length) {
        val cp = text.codePointAt(i)
        val word = !PyStr.isSpace(cp)
        if (word && !inWord) count++
        inWord = word
        i += Character.charCount(cp)
    }
    return count
}
