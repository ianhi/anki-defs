package com.ianhuntisaak.defs.core.prompts

import com.ianhuntisaak.defs.core.shared.ChatLimits
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import com.ianhuntisaak.defs.core.shared.PromptKey
import com.ianhuntisaak.defs.core.shared.PromptTemplate
import com.ianhuntisaak.defs.core.shared.PromptVariables
import com.ianhuntisaak.defs.core.shared.SharedFiles
import com.ianhuntisaak.defs.core.text.codePointLength

/** The Reader's title prompt shows the model only this many code points of a Text. */
const val TITLE_SOURCE_CHARS = 1_500

/**
 * Builds every prompt the app sends from the shared templates and an explicit language. Pure and
 * immutable, so safe to share across threads; it makes no AI call. The chat and document builders
 * are extensions in `ChatPrompts.kt` and `DocumentPrompts.kt`. Matches `services/prompt_builder.py`.
 */
class PromptBuilder(
    private val templates: Map<PromptKey, PromptTemplate>,
    private val variables: PromptVariables,
    internal val chat: ChatLimits,
) {
    constructor(files: SharedFiles) : this(files.prompts, files.variables, files.limits.chat)

    internal fun template(key: PromptKey): PromptTemplate = templates.getValue(key)

    /** [template]'s system text with the language and shared substitutions applied. Matches `render_prompt`. */
    fun render(template: String, language: LanguageDefinition, transliteration: Boolean): String =
        renderSystem(template, transliteration, language, variables)

    /** The system prompt of [key] for [language]. */
    internal fun system(key: PromptKey, language: LanguageDefinition, transliteration: Boolean = false): String =
        render(template(key).system, language, transliteration)

    /** The five chat system prompts. Matches `get_system_prompts`. */
    fun systemPrompts(language: LanguageDefinition, transliteration: Boolean): SystemPrompts {
        val englishToTarget = template(PromptKey.EnglishToTarget)
        return SystemPrompts(
            word = system(PromptKey.Word, language, transliteration),
            focusedWords = system(PromptKey.FocusedWords, language, transliteration),
            englishToTarget = render(englishToTarget.system, language, transliteration),
            englishToTargetFocused = render(englishToTarget.systemFocused ?: englishToTarget.system, language, transliteration),
            sentence = system(PromptKey.Sentence, language, transliteration),
        )
    }

    /** The one-string relemmatize prompt. Matches `get_relemmatize_prompt`. */
    fun relemmatize(word: String, sentence: String?, language: LanguageDefinition): String =
        template(PromptKey.Relemmatize).system.fill(
            "word" to word,
            "context" to if (sentence.isNullOrEmpty()) "" else "\nContext sentence: $sentence",
            "targetLanguage" to language.name,
            "relemmatizeRules" to language.lemmaExamples.relemmatize,
        )

    /**
     * Re-making a card's shortened sentence. [previous] is the shortening the user wants replaced,
     * [note] their hint. Matches `get_shorten_prompt`.
     */
    fun shorten(
        sentence: String,
        word: String,
        language: LanguageDefinition,
        previous: String? = null,
        note: String? = null,
    ): PromptPair {
        val template = template(PromptKey.ShortenSentence)
        return PromptPair(
            system = render(template.system, language, transliteration = false),
            user = template.user.fill(
                "sentence" to sentence,
                "word" to word,
                "previous" to if (previous.isNullOrEmpty()) "" else "\n\nPrevious attempt: $previous",
                "userContext" to userNote(note),
            ),
        )
    }

    /**
     * The batch lemmatization prompt: each distinct sentence is listed once and forms point to it
     * by number; forms without a surface are skipped. Matches `get_lemmatize_batch_prompt`.
     */
    fun lemmatizeBatch(forms: List<LemmaForm>, language: LanguageDefinition): PromptPair {
        val template = template(PromptKey.LemmatizeBatch)
        val sentenceNumbers = LinkedHashMap<String, Int>()
        val formLines = forms.filter { it.surface.isNotEmpty() }.map { form ->
            if (form.sentence.isEmpty()) {
                "- ${form.surface}"
            } else {
                val number = sentenceNumbers.getOrPut(form.sentence) { sentenceNumbers.size + 1 }
                "- ${form.surface} (sentence $number)"
            }
        }
        val sentenceLines = sentenceNumbers.map { (sentence, number) -> "$number. $sentence" }
        return PromptPair(
            system = render(template.system, language, transliteration = false),
            user = template.user.fill(
                "sentences" to sentenceLines.joinToString("\n").ifEmpty { "(none)" },
                "formsList" to formLines.joinToString("\n"),
            ),
        )
    }

    /**
     * The graded-story prompt, built for the provider's prefix cache: the system text depends only
     * on the language and the user message starts with the known-word list. Matches `get_graded_story_prompt`.
     */
    fun gradedStory(request: StoryRequest, language: LanguageDefinition): PromptPair {
        val template = template(PromptKey.GradedStory)
        val descriptor = requireNotNull(template.levels[request.level]) { "unknown story level: ${request.level}" }
        return PromptPair(
            system = render(template.system, language, transliteration = false),
            user = template.user.fill(
                "levelDescriptor" to descriptor,
                "lengthWords" to request.lengthWords.toString(),
                "targetKnownPct" to request.targetKnownPct.toString(),
                "level" to request.level,
                "topic" to request.topic.ifEmpty { "(your choice)" },
                "targetWords" to request.targetWords.joinToString(", ").ifEmpty { "(none)" },
                "knownCount" to request.knownWords.size.toString(),
                "knownWords" to request.knownWords.joinToString(", "),
            ),
        )
    }

    /** The Reader's page-photo transcription prompt. Matches `build_reader_transcribe_prompt`. */
    fun readerTranscribe(language: LanguageDefinition): PromptPair {
        val template = template(PromptKey.ReaderTranscribe)
        return PromptPair(render(template.system, language, transliteration = false), template.user)
    }

    /** The title suggestion for a Text from its first [TITLE_SOURCE_CHARS] code points. Matches `build_text_title_prompt`. */
    fun textTitle(text: String, language: LanguageDefinition): PromptPair {
        val template = template(PromptKey.TextTitle)
        val start = text.offsetByCodePoints(0, minOf(TITLE_SOURCE_CHARS, text.codePointLength()))
        return PromptPair(
            system = render(template.system, language, transliteration = false),
            user = template.user.fill("text" to text.substring(0, start)),
        )
    }

    /**
     * Merging the user's customized card template ([current], A) with the latest official one
     * ([proposed], B). Names no language, so nothing is rendered into the system text. Matches
     * `build_template_merge_prompt`.
     */
    fun templateMerge(current: String, proposed: String): PromptPair {
        val template = template(PromptKey.TemplateMerge)
        return PromptPair(template.system, template.user.fill("current" to current, "proposed" to proposed))
    }

    /** Passage translation with the sentences numbered from 1. Matches `get_translate_passage_prompt`. */
    fun translatePassage(sentences: List<String>, passage: String, language: LanguageDefinition): PromptPair {
        val template = template(PromptKey.TranslatePassage)
        return PromptPair(
            system = render(template.system, language, transliteration = false),
            user = template.user.fill(
                "passage" to passage,
                "numberedSentences" to sentences.mapIndexed { i, s -> "${i + 1}. $s" }.joinToString("\n"),
            ),
        )
    }

    /** The distractor prompt; its system text names the target language. Matches `get_distractor_prompt`. */
    fun distractors(word: String, sentence: String, definition: String, language: LanguageDefinition): PromptPair {
        val template = template(PromptKey.Distractors)
        return PromptPair(
            system = render(template.system, language, transliteration = false),
            user = template.user.fill("word" to word, "sentence" to sentence, "definition" to definition),
        )
    }
}

/** The user-note suffix of a user message, empty without a note. */
internal fun userNote(note: String?): String = if (note.isNullOrEmpty()) "" else "\n\n(User note: $note)"
