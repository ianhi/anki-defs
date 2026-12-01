package com.ianhuntisaak.defs.core.cards

import com.ianhuntisaak.defs.core.text.PyStr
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
 * Instruction of the one repair call [parseModelJsonHealing] makes (`ai.get_json_completion` with
 * purpose `json-heal`), with the malformed reply as the user message.
 */
const val JSON_HEAL_INSTRUCTION = "Fix the following malformed JSON. Return ONLY valid JSON, nothing else."

/**
 * Parses [raw]; when it is malformed, asks [heal] once for a repaired reply and parses that.
 * Matches `_utils.parse_json_with_healing`.
 *
 * [heal] is the only paid step: the caller passes a call through the gateway (instruction
 * [JSON_HEAL_INSTRUCTION], user text the malformed reply, purpose `json-heal`) and returns the
 * reply's text, recording its usage there. It runs at most once and its own failure is never
 * retried here. A second [ModelJson.Malformed] is returned to the caller as the final answer.
 */
suspend fun parseModelJsonHealing(raw: String, heal: suspend (malformed: String) -> String): ModelJson =
    when (val first = parseModelJson(raw)) {
        is ModelJson.Valid -> first
        is ModelJson.Malformed -> parseModelJson(heal(raw))
    }

/** `re.sub("^```(?:json)?\s*\n?", "")` then `re.sub("\n?```\s*$", "")`, each applied once. */
private fun String.withoutCodeFence(): String {
    val opened = if (startsWith(FENCE)) {
        removePrefix(FENCE).removePrefix("json").dropWhile { PyStr.isSpace(it.code) }
    } else {
        this
    }
    val closed = opened.trimEnd { PyStr.isSpace(it.code) }
    return if (closed.endsWith(FENCE)) closed.removeSuffix(FENCE).removeSuffix("\n") else opened
}

private const val FENCE = "```"
