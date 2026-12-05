package com.ianhuntisaak.defs.core.scenarios

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/** A `{{name}}` that no earlier step captured. */
class UnknownVariable(val name: String) : IllegalStateException("no earlier step captured '$name'")

/**
 * Values captured from earlier responses (ids the server made). `{{name}}` inside any string of a
 * later request, or of a step's expectation, is replaced by the captured text. Matches
 * `test_route_scenarios.substitute` and `capture_value`.
 */
class Variables {
    private val values = mutableMapOf<String, String>()

    operator fun set(name: String, value: String) {
        values[name] = value
    }

    fun fill(text: String): String = PLACEHOLDER.replace(text) { match ->
        values[match.groupValues[1]] ?: throw UnknownVariable(match.groupValues[1])
    }

    fun fill(element: JsonElement): JsonElement = when (element) {
        is JsonPrimitive -> if (element.isString) JsonPrimitive(fill(element.content)) else element
        is JsonArray -> JsonArray(element.map(::fill))
        is JsonObject -> JsonObject(element.mapValues { fill(it.value) })
    }

    fun fill(expected: Expected): Expected = when (expected) {
        is Expected.Scalar -> Expected.Scalar(fill(expected.value) as JsonPrimitive)
        is Expected.Fields -> Expected.Fields(expected.fields.mapValues { fill(it.value) })
        is Expected.Items -> Expected.Items(expected.items.map(::fill))
        is Expected.AnyValue, Expected.Ignore -> expected
    }

    private companion object {
        // Spelled out: no `\w` (enforced), the placeholder names are letters, digits and underscore.
        val PLACEHOLDER = Regex("\\{\\{([A-Za-z0-9_]+)\\}\\}")
    }
}

/** The string or number at a dotted [path] of this JSON value (list items by index), else null. */
fun JsonElement.captureAt(path: String): String? {
    var node: JsonElement = this
    for (part in path.split('.')) {
        val current = node
        node = when (current) {
            is JsonArray -> part.toIntOrNull()?.let(current::getOrNull)
            is JsonObject -> current[part]
            else -> null
        } ?: return null
    }
    val primitive = node as? JsonPrimitive ?: return null
    return primitive.takeUnless { it is JsonNull || (!it.isString && it.content in setOf("true", "false")) }?.content
}
