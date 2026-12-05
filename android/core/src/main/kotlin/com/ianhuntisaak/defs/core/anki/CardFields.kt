package com.ianhuntisaak.defs.core.anki

import com.ianhuntisaak.defs.core.text.DIGIT_CLASS
import com.ianhuntisaak.defs.core.text.textRegex
import kotlinx.serialization.Serializable

// Matches `services/note_types.py`: the field map of a note from a card, and where audio goes.

/** A card as the client sends it to be added. */
data class NoteContent(
    val word: String,
    val definition: String,
    val nativeDefinition: String,
    val example: String,
    val translation: String,
)

/** Which of a vocab note's cards to generate; the matching gate fields are set to `1` or left empty. */
@Serializable
data class VocabTemplates(val recognition: Boolean = true, val production: Boolean = false, val listening: Boolean = true)

/** A wrong answer for a multiple-choice cloze, with its gloss (wire shape of `POST /api/chat/distractors`). */
@Serializable
data class Distractor(val word: String, val definition: String = "")

/** The fields a multiple-choice cloze note has for wrong answers. */
private const val DISTRACTOR_SLOTS = 3

private val BOLD = Regex("""\*\*([^*]+)\*\*""")
private val CLOZE = textRegex("""\{\{c$DIGIT_CLASS+::(.*?)(?:::.*?)?\}\}""")

/**
 * The field map of an Anki note for [type]. [distractors] fill a multiple-choice cloze's wrong
 * answers (the first three; without them the card offers only the answer) and [vocabTemplates]
 * a vocab note's card gates. Throws [IllegalArgumentException] when a cloze type's example marks
 * no word. Matches `note_types.build_card_fields`.
 */
fun NoteContent.cardFields(
    type: CardType,
    vocabTemplates: VocabTemplates = VocabTemplates(),
    distractors: List<Distractor> = emptyList(),
): Map<String, String> = when (type) {
    CardType.Vocab -> vocabFields(vocabTemplates)
    CardType.Cloze -> clozeFields()
    CardType.McCloze -> mcClozeFields(distractors)
}

private fun NoteContent.vocabFields(templates: VocabTemplates) = mapOf(
    "Word" to word,
    "Definition" to definition,
    "NativeDefinition" to nativeDefinition,
    "Example" to example.boldToHtml(),
    "Translation" to translation.boldToHtml(),
    "Image" to "",
    "WordAudio" to "",
    "ExampleAudio" to "",
    "EnableRecognition" to templates.recognition.flag(),
    "EnableProduction" to templates.production.flag(),
    "EnableListening" to templates.listening.flag(),
)

private fun NoteContent.clozeFields() = mapOf(
    "Text" to clozeText(word, example),
    "English" to translation.boldToHtml(),
    "FullSentence" to example.plainSentence(),
    "ShowEnglish" to "",
    "Tense" to "",
    "Image" to "",
    "FullSentenceAudio" to "",
)

private fun NoteContent.mcClozeFields(distractors: List<Distractor>): Map<String, String> {
    val options = List(DISTRACTOR_SLOTS) { distractors.getOrNull(it) ?: Distractor("") }
    return buildMap {
        put("Text", clozeText(word, example, singleCard = true))
        put("FullSentence", example.plainSentence())
        put("Answer", word)
        put("AnswerDef", definition)
        options.forEachIndexed { i, option ->
            put("Distractor${i + 1}", option.word)
            put("Distractor${i + 1}Def", option.definition)
        }
        put("Explanation", nativeDefinition)
        listOf("SentenceAnalysis", "Level", "Focus", "TatoebaID", "FullSentenceAudio", "AnswerAudio")
            .forEach { put(it, "") }
        (1..DISTRACTOR_SLOTS).forEach { put("Distractor${it}Audio", "") }
    }
}

/**
 * The `Text` field of a cloze note. Ready-made `{{cN::…}}` markup in [example] (or in [word],
 * which photo cloze sends it as) is kept; otherwise each `**marked**` span of [example] becomes
 * a blank, numbered c1, c2, … or all c1 when [singleCard] (a multiple-choice note has one
 * answer). Throws [IllegalArgumentException] when nothing is marked, since Anki cannot make a
 * cloze card without a blank. Matches `note_types.cloze_text`.
 */
fun clozeText(word: String, example: String, singleCard: Boolean = false): String {
    listOf(example, word).firstOrNull { CLOZE.containsMatchIn(it) }?.let { return it }
    var blanks = 0
    val text = BOLD.replace(example) { match ->
        blanks++
        "{{c${if (singleCard) 1 else blanks}::${match.groupValues[1]}}}"
    }
    require(blanks > 0) { "No word is marked in the example sentence, so there is nothing to blank out." }
    return text
}

/** The sentence as read aloud: blanks filled in, bold markers dropped. */
internal fun String.plainSentence(): String =
    BOLD.replace(CLOZE.replace(this) { it.groupValues[1] }) { it.groupValues[1] }

/** Anki renders fields as HTML. */
private fun String.boldToHtml(): String = BOLD.replace(this) { "<b>${it.groupValues[1]}</b>" }

/** Anki treats a non-empty field as true. */
private fun Boolean.flag(): String = if (this) "1" else ""

/**
 * [fields] with audio references added, from [speak], which returns a `[sound:file.mp3]`
 * reference for a text or null when it could not make the clip (that field stays empty). Texts
 * are spoken in order: vocab the [word] then the [example]; cloze the full sentence; multiple
 * choice the full sentence then the answer. Matches `note_types.embed_audio_fields`.
 *
 * [speak] is where the paid TTS call goes (through the gateway); this function adds no call of
 * its own and never retries one.
 */
suspend fun embedAudioFields(
    fields: Map<String, String>,
    type: CardType,
    word: String,
    example: String,
    speak: suspend (text: String) -> String?,
): Map<String, String> {
    val audio = mutableMapOf<String, String>()
    suspend fun clip(field: String, text: String) {
        speak(text)?.takeIf { it.isNotEmpty() }?.let { audio[field] = it }
    }
    when (type) {
        CardType.Vocab -> {
            clip("WordAudio", word)
            clip("ExampleAudio", example)
        }
        CardType.Cloze -> clip("FullSentenceAudio", fields["FullSentence"].orEmpty())
        CardType.McCloze -> {
            clip("FullSentenceAudio", fields["FullSentence"].orEmpty())
            clip("AnswerAudio", fields["Answer"].orEmpty())
        }
    }
    return fields + audio
}
