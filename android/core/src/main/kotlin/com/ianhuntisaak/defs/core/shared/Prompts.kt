package com.ianhuntisaak.defs.core.shared

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** The prompt templates, each in its own file under `shared/prompts/`. Matches `shared_files._PROMPT_FILES`. */
enum class PromptKey(val file: String) {
    Word("single-word.json"),
    FocusedWords("focused-words.json"),
    Relemmatize("relemmatize.json"),
    EnglishToTarget("english-to-target.json"),
    Sentence("sentence.json"),
    Distractors("distractors.json"),
    PhotoExtract("photo-extract.json"),
    PhotoGenerate("photo-generate.json"),
    PdfScout("pdf-scout.json"),
    PdfVocabExtract("pdf-vocab-extract.json"),
    PdfPassageExtract("pdf-passage-extract.json"),
    PhotoClozeTranscribe("photo-cloze-transcribe.json"),
    PhotoClozeExtract("photo-cloze-extract.json"),
    TranslatePassage("translate-passage.json"),
    LemmatizeBatch("lemmatize-batch.json"),
    GradedStory("graded-story.json"),
    ReaderTranscribe("reader-transcribe.json"),
    TextTitle("text-title.json"),
    ShortenSentence("shorten-sentence.json"),
    TemplateMerge("template-merge.json"),
}

/** The file holding the substitutions shared by all templates. */
const val PROMPT_VARIABLES_FILE = "variables.json"

/**
 * One prompt file. [system] is in every file; the rest only in the files that use them (which
 * ones is the prompt builder's business). Placeholders (`{{name}}`) are filled by the builder.
 */
@Serializable
data class PromptTemplate(
    val system: String,
    @SerialName("user_template") val userTemplate: String? = null,
    @SerialName("system_focused") val systemFocused: String? = null,
    @SerialName("user_template_focused") val userTemplateFocused: String? = null,
    @SerialName("shorten_request") val shortenRequest: String? = null,
    /** CEFR level → description, in file order (graded story only). */
    val levels: Map<String, String> = emptyMap(),
)

/** `variables.json`: text substituted into every template. */
@Serializable
data class PromptVariables(
    val outputRules: String,
    val jsonOutputRule: String = "",
    val shortenRules: String = "",
)
