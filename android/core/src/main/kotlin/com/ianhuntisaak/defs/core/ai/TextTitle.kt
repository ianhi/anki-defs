package com.ianhuntisaak.defs.core.ai

import com.ianhuntisaak.defs.core.cost.Usage
import com.ianhuntisaak.defs.core.prompts.PromptPair
import com.ianhuntisaak.defs.core.text.PyStr
import com.ianhuntisaak.defs.core.text.pyLength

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
 * [maxChars] code points and trimmed again; null when nothing is left. Python's `str.strip()` and
 * `[:n]` count code points, as do [PyStr.strip] and [pyLength]; every quote mark is one UTF-16 unit.
 */
internal fun cleanTitle(reply: String, maxChars: Int): String? {
    val unquoted = PyStr.strip(PyStr.strip(reply).trim { it in TITLE_QUOTES })
    val cut = if (unquoted.pyLength() > maxChars) unquoted.substring(0, unquoted.offsetByCodePoints(0, maxChars)) else unquoted
    return PyStr.strip(cut).ifEmpty { null }
}
