package com.ianhuntisaak.defs.core.conformance

import com.ianhuntisaak.defs.core.anki.normalizeWord
import com.ianhuntisaak.defs.core.cost.padded
import com.ianhuntisaak.defs.core.server.ClientError
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/**
 * `"module.function"` → the Kotlin port, taking the case `input`, and the neutral error kinds. The same
 * registry as `python-server/tests/conformance/registry.py`. A function moves here from
 * `conformance-pending.json` when its port lands.
 */
object Registry {
    val functions: Map<String, (JsonElement) -> JsonElement> = mapOf(
        "headwords.normalize_word" to { i -> JsonPrimitive(normalizeWord(i.str("text"))) },
        // cost: ai_circuit
        "ai_circuit.padded" to { i -> JsonPrimitive(padded(i.jsonObject.getValue("calls").jsonPrimitive.int)) },
        "ai_circuit.timeline" to ::runTimeline,
    )

    private fun JsonElement.str(key: String): String = jsonObject.getValue(key).jsonPrimitive.content

    /** The result of a registered function: its value, or the neutral form of an error it raised. */
    sealed interface Outcome {
        data class Value(val value: JsonElement) : Outcome
        data class Error(val error: JsonObject) : Outcome
    }

    /**
     * Runs [fn]; the exceptions that have a neutral error kind become [Outcome.Error], any other
     * propagates. Subclasses come before their bases (`value_error` stays last).
     */
    fun run(fn: (JsonElement) -> JsonElement, input: JsonElement): Outcome =
        try {
            Outcome.Value(fn(input))
        } catch (e: ClientError) {
            Outcome.Error(errorOf("client_error", "status" to JsonPrimitive(e.status)))
        } catch (_: IllegalArgumentException) {
            Outcome.Error(errorOf("value_error"))
        }

    private fun errorOf(kind: String, vararg extra: Pair<String, JsonElement>): JsonObject =
        buildJsonObject {
            put("kind", JsonPrimitive(kind))
            extra.forEach { (key, value) -> put(key, value) }
        }
}
