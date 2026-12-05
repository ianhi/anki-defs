package com.ianhuntisaak.defs.core.cards

import com.ianhuntisaak.defs.core.anki.NoteInfo
import kotlinx.serialization.Serializable

/** The five texts that make up a flashcard. Wire shape of `types.ts` `CardContent`. */
@Serializable
data class CardContent(
    val word: String,
    val definition: String,
    val nativeDefinition: String,
    val exampleSentence: String,
    val sentenceTranslation: String,
)

/**
 * A card as the client shows it before the user adds it. Wire shape of `types.ts` `CardPreview`
 * (flat, so it repeats [CardContent]'s fields); encode with `explicitNulls = false`.
 */
@Serializable
data class CardPreview(
    val word: String,
    val definition: String,
    val nativeDefinition: String,
    val exampleSentence: String,
    val sentenceTranslation: String,
    /** The word is already in the deck. */
    val alreadyExists: Boolean,
    /** The note that is already there, when its content could be read. */
    val existingCard: CardContent? = null,
    val spellingCorrection: String? = null,
    val shortenedSentence: String? = null,
    val shortenedTranslation: String? = null,
    /** Tags applied when the user adds the card (the PDF flow's); left out when none. */
    val tags: List<String>? = null,
)

/**
 * Previews for [cards], each checked against [existing] (the duplicate-check result by word, null
 * or absent for a new word). A spelling correction is applied to the sentences. A note with id 0
 * is an offline stub: it exists but has no content to compare. Matches
 * `card_extraction.build_card_previews`, minus its unused deck argument.
 */
fun buildCardPreviews(cards: List<ValidatedCard>, existing: Map<String, NoteInfo?>): List<CardPreview> =
    cards.map { card ->
        val note = existing[card.word]
        val correction = card.spellingCorrection
        fun corrected(sentence: String) = if (correction != null) applySpellingCorrection(sentence, correction) else sentence
        CardPreview(
            word = card.word,
            definition = card.definition,
            nativeDefinition = card.nativeDefinition,
            exampleSentence = corrected(card.exampleSentence),
            sentenceTranslation = card.sentenceTranslation,
            alreadyExists = note != null,
            existingCard = note?.takeIf { it.noteId != 0L }?.toCardContent(),
            spellingCorrection = correction,
            shortenedSentence = card.shortening?.let { corrected(it.sentence) },
            shortenedTranslation = card.shortening?.translation,
        )
    }

/** The first non-empty field among each content slot's names; `Front` is the legacy headword field. */
private fun NoteInfo.toCardContent() = CardContent(
    word = firstValue("Word", "Front"),
    definition = firstValue("Definition"),
    nativeDefinition = firstValue("NativeDefinition"),
    exampleSentence = firstValue("Example"),
    sentenceTranslation = firstValue("Translation"),
)

private fun NoteInfo.firstValue(vararg names: String): String =
    names.firstNotNullOfOrNull { fields[it]?.value?.ifEmpty { null } }.orEmpty()
