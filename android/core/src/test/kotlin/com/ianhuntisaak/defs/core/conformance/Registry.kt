package com.ianhuntisaak.defs.core.conformance

import com.ianhuntisaak.defs.core.anki.Headwords
import com.ianhuntisaak.defs.core.server.ClientError
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlin.reflect.KClass

/**
 * `"module.function"` → the Kotlin port, taking the case `input`; neutral error kinds. The same
 * registry as `python-server/tests/conformance/registry.py`. A function moves here from
 * `conformance-pending.json` when its port lands.
 */
object Registry {
    val functions: Map<String, (JsonElement) -> JsonElement> = mapOf(
        "headwords.normalize_word" to { i -> JsonPrimitive(Headwords.normalizeWord(i.str("text"))) },
    )

    private fun JsonElement.str(key: String): String = jsonObject.getValue(key).jsonPrimitive.content

    /** First match wins: subclasses before their bases (`value_error` stays last). */
    val errors: List<Pair<KClass<out Exception>, (Exception) -> JsonObject>> = listOf(
        ClientError::class to { e ->
            buildJsonObject {
                put("kind", JsonPrimitive("client_error"))
                put("status", JsonPrimitive((e as ClientError).status))
            }
        },
        IllegalArgumentException::class to { _ -> buildJsonObject { put("kind", JsonPrimitive("value_error")) } },
    )
}
