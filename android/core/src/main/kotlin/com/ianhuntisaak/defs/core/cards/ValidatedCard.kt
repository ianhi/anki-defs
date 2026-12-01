package com.ianhuntisaak.defs.core.cards

import kotlinx.serialization.Serializable

/** One plausible intended word for an ambiguous misspelling. Wire shape of `types.ts` `SpellingCandidate`. */
@Serializable
data class SpellingCandidate(val word: String, val meaning: String)

/** What the model reported about a requested word. */
sealed interface Finding {
    /** A real word with a meaning: a card can be made. */
    data object Found : Finding

    /** The model found no meaning or natural equivalent. */
    data object NotFound : Finding

    /**
     * Not a real word and several real ones are plausible: no card is made from a guess.
     * [misspelledWord] is the text as the model echoed it (may be blank, then the card's word stands in).
     */
    data class Misspelled(val misspelledWord: String, val candidates: List<SpellingCandidate>) : Finding
}

/** A flashcard-length version of the example sentence, word still bolded. */
data class Shortening(val sentence: String, val translation: String)

/**
 * One card from a model reply after validation. [spellingCorrection] is `"typed → standard"` and
 * null when the input was not a typo.
 */
data class ValidatedCard(
    val word: String = "",
    val definition: String = "",
    val nativeDefinition: String = "",
    val exampleSentence: String = "",
    val sentenceTranslation: String = "",
    val finding: Finding = Finding.Found,
    val spellingCorrection: String? = null,
    val shortening: Shortening? = null,
)
