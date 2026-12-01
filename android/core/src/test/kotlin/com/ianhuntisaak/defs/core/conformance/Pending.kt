package com.ianhuntisaak.defs.core.conformance

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonPrimitive

/** `conformance-pending.json`: functions with fixtures but no Kotlin port yet. Only shrinks. */
data class Pending(val frozen: Boolean, val functions: Set<String>) {
    companion object {
        fun load(): Pending {
            val text = checkNotNull(Pending::class.java.getResource("/conformance-pending.json")) {
                "conformance-pending.json missing from test resources"
            }.readText()
            val raw = Json.parseToJsonElement(text) as JsonObject
            return Pending(
                frozen = raw.getValue("frozen").jsonPrimitive.boolean,
                functions = raw.getValue("pending").jsonArray.map { it.jsonPrimitive.content }.toSet(),
            )
        }
    }
}
