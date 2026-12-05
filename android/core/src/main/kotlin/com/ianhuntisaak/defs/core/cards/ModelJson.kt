package com.ianhuntisaak.defs.core.cards

import com.ianhuntisaak.defs.core.cost.Usage
import com.ianhuntisaak.defs.core.cost.Completion
import com.ianhuntisaak.defs.core.text.isSpaceCodePoint
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement

/** The outcome of reading a model's reply as JSON. */
sealed interface ModelJson {
    /** The reply parsed (after dropping one markdown fence). */
    data class Valid(val value: JsonElement) : ModelJson

    /** The reply is not JSON; [reason] is the parser's message, for logs and error text. */
    data class Malformed(val reason: String) : ModelJson
}

/**
 * Drops one surrounding markdown code fence from [raw] and parses the rest. Matches
 * `_utils.parse_json_response`, which raises where this returns [ModelJson.Malformed].
 */
fun parseModelJson(raw: String): ModelJson =
    try {
        ModelJson.Valid(Json.parseToJsonElement(raw.withoutCodeFence()))
    } catch (e: SerializationException) {
        ModelJson.Malformed(e.message.orEmpty())
    }

/**
 * Instruction of the one repair call [parseModelJsonHealing] makes (`ai.get_json_completion`),
 * with the malformed reply as the user message.
 */
const val JSON_HEAL_INSTRUCTION = "Fix the following malformed JSON. Return ONLY valid JSON, nothing else."

/** A reply parsed with at most one repair: the [parsed] reply, and the [healUsage] of the repair when one was made. */
class Healed(val parsed: ModelJson, val healUsage: Usage?)

/**
 * Parses [raw]; when it is malformed, asks [heal] once for a repaired reply and parses that.
 * Matches `_utils.parse_json_with_healing`.
 *
 * [heal] is the only paid step: the caller passes a call through the gateway (instruction
 * [JSON_HEAL_INSTRUCTION], user text the malformed reply), which records its usage; the usage is
 * also returned so the caller can report it. It runs at most once and its own failure is never
 * retried here. A second [ModelJson.Malformed] is returned to the caller as the final answer.
 */
suspend fun parseModelJsonHealing(raw: String, heal: suspend (malformed: String) -> Completion): Healed =
    when (val first = parseModelJson(raw)) {
        is ModelJson.Valid -> Healed(first, healUsage = null)
        is ModelJson.Malformed -> {
            val repaired = heal(raw)
            Healed(parseModelJson(repaired.text), repaired.usage)
        }
    }

/** `re.sub("^```(?:json)?\s*\n?", "")` then `re.sub("\n?```\s*$", "")`, each applied once. */
private fun String.withoutCodeFence(): String {
    val opened = if (startsWith(FENCE)) {
        removePrefix(FENCE).removePrefix("json").dropWhile { it.code.isSpaceCodePoint() }
    } else {
        this
    }
    val closed = opened.trimEnd { it.code.isSpaceCodePoint() }
    return if (closed.endsWith(FENCE)) closed.removeSuffix(FENCE).removeSuffix("\n") else opened
}

private const val FENCE = "```"
