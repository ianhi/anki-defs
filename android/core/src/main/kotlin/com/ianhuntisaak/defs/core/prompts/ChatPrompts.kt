package com.ianhuntisaak.defs.core.prompts

import com.ianhuntisaak.defs.core.shared.PromptKey
import com.ianhuntisaak.defs.core.text.PyStr

/** A sentence longer than this many words gets a shortened version on each card. */
const val SHORTEN_MIN_WORDS = 12

/** A message of this many code points or more, or with a space, is a sentence rather than a word. */
private const val SINGLE_WORD_LIMIT = 30

/** The placeholders a user template can fill; the rest of the placeholders are language ones. */
private data class UserFields(
    val word: String = "",
    val userContext: String = "",
    val sentence: String = "",
    val highlightedWords: String = "",
    val shortenRequest: String = "",
)

/**
 * Classifies a chat [message] and picks its system prompt and user message. [highlightedWords]
 * focus the request on those words; [englishToTarget] is the English-to-target direction.
 * Matches `prompt_builder.select_prompt`.
 */
fun PromptBuilder.selectPrompt(
    prompts: SystemPrompts,
    message: String,
    highlightedWords: List<String> = emptyList(),
    userContext: String? = null,
    englishToTarget: Boolean = false,
): PromptSelection {
    val trimmed = PyStr.strip(message)
    val highlights = highlightedWords.joinToString(", ")
    val note = userContext.orEmpty()
    val focusedFallback = "Sentence: $message\n\nFocus words: $highlights"
    val hasHighlights = highlightedWords.isNotEmpty()

    return when {
        englishToTarget && hasHighlights -> PromptSelection(
            ChatMode.EnglishToTargetFocused,
            prompts.englishToTargetFocused,
            userMessage(PromptKey.EnglishToTarget, focused = true, UserFields(sentence = message, highlightedWords = highlights)) ?: focusedFallback,
        )
        englishToTarget -> PromptSelection(
            ChatMode.EnglishToTarget,
            prompts.englishToTarget,
            userMessage(PromptKey.EnglishToTarget, focused = false, UserFields(word = message, userContext = note)) ?: message,
        )
        hasHighlights -> PromptSelection(
            ChatMode.FocusedWords,
            prompts.focusedWords,
            userMessage(
                PromptKey.FocusedWords,
                focused = false,
                UserFields(sentence = message, highlightedWords = highlights, shortenRequest = shortenRequest(message)),
            ) ?: focusedFallback,
        )
        ' ' !in trimmed && trimmed.codePointCount(0, trimmed.length) < SINGLE_WORD_LIMIT -> PromptSelection(
            ChatMode.SingleWord,
            prompts.word,
            userMessage(PromptKey.Word, focused = false, UserFields(word = message, userContext = note)) ?: message,
        )
        else -> PromptSelection(
            ChatMode.SentenceTranslate,
            prompts.sentence,
            userMessage(PromptKey.Sentence, focused = false, UserFields(sentence = message, userContext = note)) ?: message,
        )
    }
}

/**
 * The user message from [key]'s template, or null when it has none or renders empty (the caller
 * then sends a plain fallback). Matches `prompt_builder.render_user_template`.
 */
private fun PromptBuilder.userMessage(key: PromptKey, focused: Boolean, fields: UserFields): String? {
    val template = template(key)
    val text = (if (focused) template.userTemplateFocused?.takeIf { it.isNotEmpty() } else null)
        ?: template.userTemplate?.takeIf { it.isNotEmpty() }
        ?: return null
    return text.fill(
        "word" to fields.word,
        "userContext" to userNote(fields.userContext),
        "sentence" to fields.sentence,
        "highlightedWords" to fields.highlightedWords,
        "shortenRequest" to fields.shortenRequest,
    ).takeIf { it.isNotEmpty() }
}

/** The line asking for shortened sentences; empty for a sentence of [SHORTEN_MIN_WORDS] words or fewer. */
private fun PromptBuilder.shortenRequest(sentence: String): String {
    val count = wordCount(sentence)
    if (count <= SHORTEN_MIN_WORDS) return ""
    return template(PromptKey.FocusedWords).shortenRequest.orEmpty().fill("wordCount" to count.toString())
}

/** Words as `str.split()` sees them: runs of code points that are not Python whitespace. */
private fun wordCount(text: String): Int {
    var count = 0
    var inWord = false
    text.codePoints().forEach { cp ->
        val isSpace = PyStr.isSpace(cp)
        if (!isSpace && !inWord) count++
        inWord = !isSpace
    }
    return count
}
