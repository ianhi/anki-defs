package com.ianhuntisaak.defs.core.scenarios

import com.ianhuntisaak.defs.core.conformance.equivalentTo
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.longOrNull

/**
 * The differences between [expected] and an [actual] parsed JSON value, empty when they match.
 * Matches the Python harness's `match`: objects compare by key set (only the expected keys when
 * [subset], recursively), lists by position and length, scalars like conformance fixtures.
 */
fun mismatches(expected: Expected, actual: JsonElement, where: String, subset: Boolean = false): List<String> =
    when (expected) {
        Expected.Ignore -> emptyList()
        is Expected.AnyValue ->
            if (expected.kind.accepts(actual)) emptyList() else listOf("$where: expected ${expected.kind.wire}, got $actual")
        is Expected.Fields -> objectMismatches(expected, actual, where, subset)
        is Expected.Items -> listMismatches(expected, actual, where, subset)
        is Expected.Scalar ->
            if (expected.value.equivalentTo(actual)) emptyList() else listOf("$where: expected ${expected.value}, got $actual")
    }

private fun objectMismatches(expected: Expected.Fields, actual: JsonElement, where: String, subset: Boolean): List<String> {
    if (actual !is JsonObject) return listOf("$where: expected an object, got $actual")
    val extra = actual.keys - expected.fields.keys
    return buildList {
        if (extra.isNotEmpty() && !subset) add("$where: unexpected keys ${extra.sorted()}")
        for ((key, value) in expected.fields) {
            val found = actual[key]
            if (found == null) add("$where.$key: missing") else addAll(mismatches(value, found, "$where.$key", subset))
        }
    }
}

private fun listMismatches(expected: Expected.Items, actual: JsonElement, where: String, subset: Boolean): List<String> {
    if (actual !is JsonArray || actual.size != expected.items.size) {
        return listOf("$where: expected a list of ${expected.items.size}, got $actual")
    }
    return expected.items.zip(actual).flatMapIndexed { i, (e, a) -> mismatches(e, a, "$where[$i]", subset) }
}

private fun AnyKind.accepts(actual: JsonElement): Boolean {
    val value = actual as? JsonPrimitive ?: return false
    return when (this) {
        AnyKind.Text -> value.isString
        AnyKind.Numeric -> value.isNumber()
        // A non-negative integer (an Anki note id) or a non-empty string (a generated id).
        AnyKind.Id -> if (value.isString) value.content.isNotEmpty() else value.isNumber() && (value.longOrNull ?: -1) >= 0
    }
}

/** A JSON number: not a string, a boolean or null. */
private fun JsonPrimitive.isNumber() = this !is JsonNull && !isString && booleanOrNull == null && doubleOrNull != null

/**
 * The JSON payloads of an SSE body's `data:` lines, in order. Frames end at a blank line; comment
 * lines (`: ping` heartbeats) and frames without `data:` are dropped, so how many heartbeats a
 * backend sent never matters.
 */
fun parseEventStream(body: String): List<JsonElement> =
    body.replace("\r\n", "\n").split("\n\n").mapNotNull { frame ->
        val data = frame.lines().filter { it.startsWith("data:") }.map { it.removePrefix("data:").removePrefix(" ") }
        if (data.isEmpty()) null else Json.parseToJsonElement(data.joinToString("\n"))
    }
