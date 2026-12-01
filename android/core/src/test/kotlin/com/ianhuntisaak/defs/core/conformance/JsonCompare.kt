package com.ianhuntisaak.defs.core.conformance

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlin.math.abs
import kotlin.math.max

private const val TOLERANCE = 1e-12

/** Equality of parsed JSON with the Python runner's rules (`runner.json_equal`). */
fun JsonElement.equivalentTo(other: JsonElement): Boolean = when {
    this is JsonNull || other is JsonNull -> this is JsonNull && other is JsonNull
    this is JsonObject && other is JsonObject -> keys == other.keys && keys.all { getValue(it).equivalentTo(other.getValue(it)) }
    this is JsonArray && other is JsonArray -> size == other.size && indices.all { this[it].equivalentTo(other[it]) }
    this is JsonPrimitive && other is JsonPrimitive -> primitivesEquivalent(this, other)
    else -> false
}

private fun primitivesEquivalent(a: JsonPrimitive, b: JsonPrimitive): Boolean {
    if (a.isString || b.isString) return a.isString && b.isString && a.content == b.content
    val boolA = a.booleanOrNull
    val boolB = b.booleanOrNull
    if (boolA != null || boolB != null) return boolA == boolB
    val x = a.doubleOrNull ?: return false
    val y = b.doubleOrNull ?: return false
    // math.isclose(rel_tol=1e-12, abs_tol=1e-12)
    return abs(x - y) <= max(TOLERANCE * max(abs(x), abs(y)), TOLERANCE)
}
