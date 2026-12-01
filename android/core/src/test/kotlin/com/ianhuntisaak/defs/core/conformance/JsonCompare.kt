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

/** Equality of parsed JSON with the Python runner's rules (`runner.json_equal`). */
object JsonCompare {
    private const val TOLERANCE = 1e-12

    fun equal(a: JsonElement, b: JsonElement): Boolean = when {
        a is JsonNull || b is JsonNull -> a is JsonNull && b is JsonNull
        a is JsonObject && b is JsonObject -> a.keys == b.keys && a.keys.all { equal(a.getValue(it), b.getValue(it)) }
        a is JsonArray && b is JsonArray -> a.size == b.size && a.indices.all { equal(a[it], b[it]) }
        a is JsonPrimitive && b is JsonPrimitive -> primitivesEqual(a, b)
        else -> false
    }

    private fun primitivesEqual(a: JsonPrimitive, b: JsonPrimitive): Boolean {
        if (a.isString || b.isString) return a.isString && b.isString && a.content == b.content
        val boolA = a.booleanOrNull
        val boolB = b.booleanOrNull
        if (boolA != null || boolB != null) return boolA == boolB
        val x = a.doubleOrNull ?: return false
        val y = b.doubleOrNull ?: return false
        // math.isclose(rel_tol=1e-12, abs_tol=1e-12)
        return abs(x - y) <= max(TOLERANCE * max(abs(x), abs(y)), TOLERANCE)
    }
}
