package com.ianhuntisaak.defs.core.ai

import com.ianhuntisaak.defs.core.cost.Usage
import com.ianhuntisaak.defs.core.prompts.PromptPair
import com.ianhuntisaak.defs.core.text.trimSpace
import com.ianhuntisaak.defs.core.text.codePointLength

/** A title for a Text, or null when the model's reply held nothing usable; the call is recorded either way. */
data class TitleSuggestion(val title: String?, val usage: Usage)

/**
 * One paid call for a short title with [prompt], on [model] (the registry's cheap model, whatever
 * the user chose for chat). The reply is cleaned by [cleanTitle] to at most [maxChars] code
 * points. Never retried. Matches `ai.suggest_text_title`.
 */
suspend fun Ai.suggestTextTitle(prompt: PromptPair, model: String, maxChars: Int): TitleSuggestion {
    val reply = textCompletion(prompt.system, prompt.user, model = model)
    return TitleSuggestion(cleanTitle(reply.text, maxChars), reply.usage)
}

private const val TITLE_QUOTES = "\"'`*«»“”"

/**
 * The reply as a title: whitespace and quote or emphasis marks trimmed from both ends, cut to
 * [maxChars] code points and trimmed again; null when nothing is left. The cut counts code points, as does [codePointLength];
 * every quote mark is one UTF-16 unit.
 */
internal fun cleanTitle(reply: String, maxChars: Int): String? {
    val unquoted = reply.trimSpace().trim { it in TITLE_QUOTES }.trimSpace()
    val cut = if (unquoted.codePointLength() > maxChars) unquoted.substring(0, unquoted.offsetByCodePoints(0, maxChars)) else unquoted
    return cut.trimSpace().ifEmpty { null }
}
