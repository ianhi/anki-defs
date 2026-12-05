package com.ianhuntisaak.defs.core.ai

import com.ianhuntisaak.defs.core.cards.ModelJson
import com.ianhuntisaak.defs.core.cards.parseModelJsonHealing
import com.ianhuntisaak.defs.core.cost.Usage
import com.ianhuntisaak.defs.core.prompts.PromptPair
import kotlinx.serialization.json.JsonElement

/** A story reply: [parsed] is null when it was not JSON even after the one repair; [usage] sums the calls made. */
class StoryCompletion(val parsed: JsonElement?, val usage: Usage)

/**
 * One paid call for a graded story with [prompt] and at most [maxOutputTokens] of output; malformed
 * JSON costs at most one more call (the repair). The caller validates the shape. Never retried.
 * Matches `ai.generate_graded_story`.
 */
suspend fun Ai.gradedStory(prompt: PromptPair, maxOutputTokens: Int): StoryCompletion {
    val reply = jsonCompletion(prompt.system, prompt.user, maxOutputTokens)
    val healed = parseModelJsonHealing(reply.text) { healJson(it) }
    val parsed = (healed.parsed as? ModelJson.Valid)?.value
    return StoryCompletion(parsed, healed.healUsage?.let { reply.usage + it } ?: reply.usage)
}
