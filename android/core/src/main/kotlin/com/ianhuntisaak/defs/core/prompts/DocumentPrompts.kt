package com.ianhuntisaak.defs.core.prompts

import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import com.ianhuntisaak.defs.core.shared.PromptKey
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement

private const val DEFAULT_PHOTO_EXTRACT_USER = "Extract vocabulary from this image."
private const val DEFAULT_CLOZE_TRANSCRIBE_USER = "Transcribe this textbook exercise page."

/** Photo vocabulary extraction; [instructions] are the user's extra orders. Matches `build_photo_extract_prompt`. */
fun PromptBuilder.photoExtract(language: LanguageDefinition, instructions: String = ""): PromptPair {
    val user = template(PromptKey.PhotoExtract).userTemplate ?: DEFAULT_PHOTO_EXTRACT_USER
    return PromptPair(
        system = system(PromptKey.PhotoExtract, language),
        user = if (instructions.isEmpty()) user else "$user\n\nIMPORTANT — follow these additional instructions strictly:\n$instructions",
    )
}

/** Cards for a batch of word and definition pairs. Matches `build_photo_generate_prompt`. */
fun PromptBuilder.photoGenerate(pairs: List<WordDefinition>, language: LanguageDefinition, transliteration: Boolean): PromptPair {
    val wordList = pairs.joinToString("\n") { "- ${it.word}: ${it.definition}" }
    return PromptPair(
        system = system(PromptKey.PhotoGenerate, language, transliteration),
        user = template(PromptKey.PhotoGenerate).user.fill("wordList" to wordList),
    )
}

/** The language-independent transcription prompt for a cloze exercise page. Matches `build_cloze_transcribe_prompt`. */
fun PromptBuilder.clozeTranscribe(): PromptPair {
    val template = template(PromptKey.PhotoClozeTranscribe)
    return PromptPair(template.system, template.userTemplate ?: DEFAULT_CLOZE_TRANSCRIBE_USER)
}

/** Cloze items from a [transcription]. Matches `build_cloze_extract_prompt`. */
fun PromptBuilder.clozeExtract(transcription: String, language: LanguageDefinition, transliteration: Boolean): PromptPair =
    PromptPair(
        system = system(PromptKey.PhotoClozeExtract, language, transliteration),
        user = template(PromptKey.PhotoClozeExtract).user.fill("transcription" to transcription),
    )

/**
 * Classifying the structural PDF [sections]. They are the client's outline echoed to the model as
 * pretty-printed JSON, so they stay raw JSON rather than a typed section that would drop fields.
 * Matches `build_pdf_scout_prompt`.
 */
fun PromptBuilder.pdfScout(sections: List<JsonElement>, language: LanguageDefinition): PromptPair =
    PromptPair(
        system = system(PromptKey.PdfScout, language),
        user = template(PromptKey.PdfScout).user.fill("outline" to JsonArray(sections).toIndentedJson()),
    )

/** Vocabulary pairs from a text block. Matches `build_pdf_vocab_extract_prompt`. */
fun PromptBuilder.pdfVocabExtract(sectionText: String, language: LanguageDefinition): PromptPair =
    PromptPair(
        system = system(PromptKey.PdfVocabExtract, language),
        user = template(PromptKey.PdfVocabExtract).user.fill("sectionText" to sectionText),
    )

/** Cards from a passage and its optional glossary. Matches `build_pdf_passage_extract_prompt`. */
fun PromptBuilder.pdfPassageExtract(
    passageText: String,
    glossaryText: String,
    language: LanguageDefinition,
    transliteration: Boolean,
): PromptPair =
    PromptPair(
        system = system(PromptKey.PdfPassageExtract, language, transliteration),
        user = template(PromptKey.PdfPassageExtract).user.fill(
            "passageText" to passageText,
            "glossaryText" to glossaryText.ifEmpty { "(no glossary provided)" },
        ),
    )
