package com.ianhuntisaak.defs.core.ai

import com.ianhuntisaak.defs.core.cards.ModelJson
import com.ianhuntisaak.defs.core.cards.Shortening
import com.ianhuntisaak.defs.core.cards.parseModelJson
import com.ianhuntisaak.defs.core.cards.usableShortening
import com.ianhuntisaak.defs.core.cost.Usage
import com.ianhuntisaak.defs.core.prompts.PromptPair
import kotlinx.serialization.json.JsonObject

/** The result of re-making a card's shortened sentence; the call is recorded either way. */
sealed interface ShortenOutcome {
    val usage: Usage

    /** A sentence that keeps the word and is shorter than the original. */
    data class Made(val shortening: Shortening, override val usage: Usage) : ShortenOutcome

    /** The model's answer was not usable. */
    data class Unusable(override val usage: Usage) : ShortenOutcome
}

/**
 * One paid call for a shorter version of [sentence] with [prompt]. Never retried: the user taps
 * again. Matches the call of `routes/chat.shorten`.
 */
suspend fun Ai.shorten(prompt: PromptPair, sentence: String): ShortenOutcome {
    val reply = jsonCompletion(prompt.system, prompt.user)
    val parsed = (parseModelJson(reply.text) as? ModelJson.Valid)?.value as? JsonObject
    val shortening = parsed?.let { usableShortening(it, sentence) }
    return if (shortening != null) ShortenOutcome.Made(shortening, reply.usage) else ShortenOutcome.Unusable(reply.usage)
}
