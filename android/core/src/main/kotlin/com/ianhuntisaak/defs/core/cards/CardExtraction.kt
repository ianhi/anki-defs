package com.ianhuntisaak.defs.core.cards

import com.ianhuntisaak.defs.core.text.SPACE_CLASS
import com.ianhuntisaak.defs.core.text.textRegex
import kotlinx.serialization.Serializable

/** A "did you mean" offer for an ambiguous misspelling. Wire shape of `types.ts` `SpellingSuggestion`. */
@Serializable
data class SpellingSuggestion(val misspelled: String, val candidates: List<SpellingCandidate>)

/** A non-error "no card generated" message for a word, with the model's guesses for a misspelling. */
@Serializable
data class NotFoundNotice(val word: String, val message: String, val spellingSuggestion: SpellingSuggestion? = null)

/** Cards to build previews from, and a notice for every card that is not one. */
data class NotFoundSplit(val found: List<ValidatedCard>, val notices: List<NotFoundNotice>)

/**
 * Separates real cards from those the model flagged not found or misspelled. [inputs] are the
 * user's words in request order, standing in for a blank `word` on a flagged card. Matches
 * `card_extraction.split_not_found`.
 */
fun List<ValidatedCard>.splitNotFound(inputs: List<String>, englishInput: Boolean): NotFoundSplit {
    val notices = mutableListOf<NotFoundNotice>()
    val found = filterIndexed { index, card ->
        if (card.finding == Finding.Found) return@filterIndexed true
        val word = card.word.ifEmpty { inputs.getOrElse(index) { "" } }
        notices += when (val finding = card.finding) {
            is Finding.Misspelled -> {
                val misspelled = finding.misspelledWord.ifEmpty { word }
                NotFoundNotice(
                    word = word,
                    message = "“$misspelled” isn't a recognized word.",
                    spellingSuggestion = SpellingSuggestion(misspelled, finding.candidates),
                )
            }
            else -> NotFoundNotice(word, notFoundMessage(word, englishInput))
        }
        false
    }
    return NotFoundSplit(found, notices)
}

private fun notFoundMessage(word: String, englishInput: Boolean): String =
    if (englishInput) {
        "“$word” doesn't have a natural equivalent — no card generated."
    } else {
        "Couldn't find a meaning for “$word” — no card generated."
    }

/** A word and its user-verified definition from a textbook. */
data class TextbookPair(val word: String, val definition: String = "")

/**
 * Replaces model definitions with textbook ones. A card's word matches a pair exactly, else the
 * first pair whose word contains it or is contained in it (lowercased), since the model may have
 * lemmatized an inflected form. A pair with an empty definition changes nothing. Matches
 * `card_extraction.inject_textbook_definitions`.
 */
fun List<ValidatedCard>.withTextbookDefinitions(pairs: List<TextbookPair>): List<ValidatedCard> {
    val exact = pairs.associate { it.word to it.definition }
    return map { card ->
        val definition = exact[card.word]?.ifEmpty { null } ?: fuzzyDefinition(card.word, pairs)
        if (definition.isNullOrEmpty()) card else card.copy(definition = definition)
    }
}

private fun fuzzyDefinition(word: String, pairs: List<TextbookPair>): String? {
    val lowered = word.lowercase()
    return pairs.firstOrNull {
        val other = it.word.lowercase()
        lowered in other || other in lowered
    }?.definition
}

private val CORRECTION = textRegex("""^(.+?)$SPACE_CLASS*→$SPACE_CLASS*(.+)$""")

/**
 * Applies a `"typed → standard"` correction to [sentence], keeping `**bold**` markers. A
 * correction without the arrow leaves the sentence as it is. Matches
 * `card_extraction.apply_spelling_correction`.
 */
fun applySpellingCorrection(sentence: String, correction: String): String {
    val (wrong, right) = CORRECTION.find(correction)?.destructured ?: return sentence
    return sentence.replace(wrong, right).replace("**$wrong**", "**$right**")
}
