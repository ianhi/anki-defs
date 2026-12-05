package com.ianhuntisaak.defs.core.prompts

import com.ianhuntisaak.defs.core.serialName
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** A rendered prompt: the system message and the user message of one AI call. */
data class PromptPair(val system: String, val user: String)

/** The rendered system prompts of the chat modes. Matches `prompt_builder.get_system_prompts`. */
data class SystemPrompts(
    val word: String,
    val focusedWords: String,
    val englishToTarget: String,
    val englishToTargetFocused: String,
    val sentence: String,
)

/** How the chat classified an input; [wire] is the mode the API reports. */
@Serializable
enum class ChatMode {
    @SerialName("single-word") SingleWord,
    @SerialName("sentence-translate") SentenceTranslate,
    @SerialName("focused-words") FocusedWords,
    @SerialName("english-to-target") EnglishToTarget,
    @SerialName("english-to-target-focused") EnglishToTargetFocused,
    ;

    val wire: String get() = serialName()

    /** Whether this is the English-to-target direction, focused or not. */
    val isEnglishToTarget: Boolean get() = this == EnglishToTarget || this == EnglishToTargetFocused
}

/** The classified chat input with the prompt pair to send for it. */
data class PromptSelection(val mode: ChatMode, val systemPrompt: String, val userMessage: String)

/** One surface form to lemmatize, with the sentence it came from when known. */
@Serializable
data class LemmaForm(val surface: String, val sentence: String = "")

/** A vocabulary word with its textbook definition, if the page gave one. */
@Serializable
data class WordDefinition(val word: String, val definition: String = "")

/** What a graded story is asked to be; [knownWords] must arrive sorted (see `graded_story.prompt_words`). */
data class StoryRequest(
    val knownWords: List<String>,
    val lengthWords: Int,
    val targetKnownPct: Int,
    /** A CEFR level named in the graded-story template. */
    val level: String,
    val topic: String = "",
    val targetWords: List<String> = emptyList(),
)
