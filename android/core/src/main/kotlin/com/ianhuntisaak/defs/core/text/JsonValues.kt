package com.ianhuntisaak.defs.core.text

import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.doubleOrNull

/** The text of a JSON string; null for an absent value, a number, a boolean, null or a structure. */
fun JsonElement?.stringOrNull(): String? = (this as? JsonPrimitive)?.takeIf { it.isString }?.content

/** The value of a JSON number; null for an absent value, a string, a boolean, null or a structure. */
fun JsonElement?.numberOrNull(): Double? = (this as? JsonPrimitive)?.takeUnless { it is JsonNull || it.isString }?.doubleOrNull
