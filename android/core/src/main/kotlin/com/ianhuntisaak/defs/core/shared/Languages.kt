package com.ianhuntisaak.defs.core.shared

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** A text that differs by whether transliteration is on (`"true"` / `"false"` in the files). */
@Serializable
data class BySwitch(
    @SerialName("true") val on: String = "",
    @SerialName("false") val off: String = "",
) {
    fun pick(enabled: Boolean): String = if (enabled) on else off
}

@Serializable
data class Transliteration(val instruction: BySwitch = BySwitch(), val marker: BySwitch = BySwitch())

@Serializable
data class LemmaExamples(val inline: String = "", val relemmatize: String = "")

@Serializable
data class SentenceAnalysis(val skipParticles: String = "")

/**
 * A language's definition: the file `shared/languages/<code>.json`, or one generated for a
 * language without a file (M2c). Fields the files always carry but a generated language lacks
 * are nullable or empty. Matches the dicts of `languages.file_language`.
 */
@Serializable
data class LanguageDefinition(
    val code: String,
    val name: String,
    val nativeName: String = "",
    /** Speech locale; null means the language [code] itself. */
    val ttsLocale: String? = null,
    val ttsSample: String? = null,
    /** Writing system; `"latin"` unless stated. Non-Latin scripts skip ASCII tokens. */
    val script: String = "latin",
    val knownSuffixes: List<String> = emptyList(),
    val derivedSuffixes: List<String> = emptyList(),
    val preamble: String,
    val lemmatizationRules: String,
    val spellingRules: String,
    val colloquialRules: String,
    val transliteration: Transliteration = Transliteration(),
    val lemmaExamples: LemmaExamples = LemmaExamples(),
    val sentenceAnalysis: SentenceAnalysis = SentenceAnalysis(),
    val definitionExamples: String = "",
    val disambiguationExample: String = "",
    val phraseRules: String = "",
    val clozeExtractionRules: String = "",
    val translationGuidelines: String = "",
) {
    val isLatinScript: Boolean get() = script == "latin"
}

/**
 * The file-backed definition for [code]: the exact code, else its base language (`es-MX` →
 * `es`); null for a custom or unknown language. Settings-free. Matches `languages.file_language`.
 */
fun Map<String, LanguageDefinition>.fileLanguage(code: String): LanguageDefinition? =
    this[code] ?: code.substringBefore('-').takeIf { it != code }?.let { this[it] }
