package com.ianhuntisaak.defs.core.prompts

import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import com.ianhuntisaak.defs.core.shared.PromptTemplate
import com.ianhuntisaak.defs.core.shared.PromptVariables

/**
 * Replaces each `{{name}}` with its value, in the order given: a value that itself contains a
 * later placeholder gets that one filled too (the shared rule blocks rely on it).
 */
internal fun String.fill(vararg substitutions: Pair<String, String>): String =
    substitutions.fold(this) { text, (name, value) -> text.replace("{{$name}}", value) }

/** The text of a template's user message; files that have one always carry it. */
internal val PromptTemplate.user: String
    get() = checkNotNull(userTemplate) { "prompt template has no user_template" }

/** The `### <Name>-Specific Rules` block. Matches `prompt_builder._build_language_rules`. */
private fun LanguageDefinition.rulesBlock(): String =
    listOf("### $name-Specific Rules\n", lemmatizationRules, "\n", spellingRules, "\n", colloquialRules)
        .joinToString("\n")

/**
 * Fills every language and global placeholder of a system [template]. Matches
 * `prompt_builder.render_prompt`.
 */
internal fun renderSystem(
    template: String,
    transliteration: Boolean,
    language: LanguageDefinition,
    variables: PromptVariables,
): String = template.fill(
    // The shared rule blocks hold language placeholders themselves, so they go first.
    "shortenRules" to variables.shortenRules,
    "preamble" to language.preamble,
    "targetLanguage" to language.name,
    "languageRules" to language.rulesBlock(),
    "transliterationInstruction" to language.transliteration.instruction.pick(transliteration),
    "translitMarker" to language.transliteration.marker.pick(transliteration),
    "lemmaExample" to language.lemmaExamples.inline,
    "relemmatizeRules" to language.lemmaExamples.relemmatize,
    "skipParticles" to language.sentenceAnalysis.skipParticles,
    "translationGuidelines" to language.translationGuidelines,
    "definitionExamples" to language.definitionExamples,
    "disambiguationExample" to language.disambiguationExample,
    "phraseRules" to language.phraseRules,
    "clozeExtractionRules" to language.clozeExtractionRules,
    "outputRules" to variables.outputRules,
    "jsonOutputRule" to variables.jsonOutputRule,
)
