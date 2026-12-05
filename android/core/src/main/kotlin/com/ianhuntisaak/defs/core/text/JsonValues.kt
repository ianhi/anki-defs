package com.ianhuntisaak.defs.core.text

import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.doubleOrNull

/** The text of a JSON string; null for an absent value, a number, a boolean, null or a structure. */
fun JsonElement?.stringOrNull(): String? = (this as? JsonPrimitive)?.takeIf { it.isString }?.content

/** The value of a JSON number; null for an absent value, a string, a boolean, null or a structure. */
fun JsonElement?.numberOrNull(): Double? = (this as? JsonPrimitive)?.takeUnless { it is JsonNull || it.isString }?.doubleOrNull

/** A JSON `true` or `false`, null for anything else (the string "true" included). */
fun JsonElement?.booleanOrNull(): Boolean? =
    (this as? JsonPrimitive)?.takeUnless { it.isString }?.content?.toBooleanStrictOrNull()

/** A JSON integer, null for anything else (a float such as `2.0` included). */
fun JsonElement?.longOrNull(): Long? = (this as? JsonPrimitive)?.takeUnless { it.isString }?.content?.toLongOrNull()
