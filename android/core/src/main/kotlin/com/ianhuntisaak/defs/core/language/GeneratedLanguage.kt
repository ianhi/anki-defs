package com.ianhuntisaak.defs.core.language

import com.ianhuntisaak.defs.core.shared.BySwitch
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import com.ianhuntisaak.defs.core.shared.LemmaExamples
import com.ianhuntisaak.defs.core.shared.Transliteration

/**
 * The generic definition for a language without a file: a custom language, or an unknown code.
 * Matches `language_resolver.default_language`. It carries no few-shot examples; the prompts
 * read fine without them.
 */
fun generatedLanguage(code: String, name: String): LanguageDefinition = LanguageDefinition(
    code = code,
    name = name,
    nativeName = name,
    preamble = "You are a $name language expert helping a learner build Anki flashcards.",
    lemmatizationRules = "**Lemmatization**: Always use the dictionary/base form " +
        "of the word, not the inflected form from the sentence.",
    spellingRules = "",
    colloquialRules = "",
    transliteration = Transliteration(
        instruction = BySwitch(
            on = " Include romanized transliteration in parentheses after each $name word.",
            off = " Do NOT include romanized transliteration/pronunciation.",
        ),
        marker = BySwitch(on = " ([transliteration])", off = ""),
    ),
    lemmaExamples = LemmaExamples(inline = "", relemmatize = "Use the dictionary/base form."),
    phraseRules = "**Phrase entries**: Vocabulary sections may contain idioms and multi-word " +
        "expressions alongside single words. Treat these as phrase entries -- keep the " +
        "full $name phrase as written, do NOT lemmatize or strip words from it.",
    clozeExtractionRules = "**Cloze extraction (fill-in-the-blank textbook exercises):**\n" +
        "- Answers must fit the blank grammatically: apply any tense, case, or " +
        "agreement the sentence or exercise heading requires.\n" +
        "- When the exercise heading names a tense or form, apply it to all answers.\n" +
        "- For generated hints (when the textbook gave none): use the dictionary form " +
        "as a single-word hint.",
    translationGuidelines = "- Pick the MOST NATURAL $name word — what a native speaker " +
        "would actually say in conversation.\n" +
        "- Prefer colloquial/spoken forms over formal/literary.",
)
