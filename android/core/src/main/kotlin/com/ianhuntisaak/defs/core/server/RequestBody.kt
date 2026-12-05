package com.ianhuntisaak.defs.core.server

import io.ktor.server.application.ApplicationCall
import io.ktor.server.request.receiveText
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/** Request bodies ignore keys this build does not model, as the Python routes do. */
@PublishedApi
internal val requestJson: Json = Json { ignoreUnknownKeys = true }

/**
 * The request body decoded as [T]. An empty body reads as `{}` (as Python's `request.json or {}`);
 * a body that is not valid JSON or does not fit [T] is a 400.
 */
suspend inline fun <reified T> ApplicationCall.receiveJson(): T {
    val text = receiveText().ifBlank { "{}" }
    return try {
        requestJson.decodeFromString<T>(text)
    } catch (e: SerializationException) {
        throw ClientError(400, "Invalid request body: ${e.message}")
    }
}

/**
 * The request body as a JSON object, for routes that tell an absent key from a `null` one or
 * answer a wrong type with their own message. Anything but an object (no body, invalid JSON, an
 * array) is a 400; with [emptyIsObject] a missing body reads as `{}`.
 */
suspend fun ApplicationCall.receiveJsonObject(emptyIsObject: Boolean = false): JsonObject {
    val text = receiveText()
    if (emptyIsObject && text.isBlank()) return JsonObject(emptyMap())
    val parsed = try {
        requestJson.parseToJsonElement(text)
    } catch (e: SerializationException) {
        null
    }
    return parsed as? JsonObject ?: throw ClientError(400, "request body must be a JSON object")
}

/** The text of a JSON string, null for anything else (absent, null, a number, a structure). */
fun JsonElement?.stringOrNull(): String? = (this as? JsonPrimitive)?.takeIf { it.isString }?.content

/** A JSON `true` or `false`, null for anything else (the string "true" included). */
fun JsonElement?.booleanOrNull(): Boolean? =
    (this as? JsonPrimitive)?.takeUnless { it.isString }?.content?.toBooleanStrictOrNull()

/** A JSON integer, null for anything else (a float such as `2.0` included). */
fun JsonElement?.longOrNull(): Long? = (this as? JsonPrimitive)?.takeUnless { it.isString }?.content?.toLongOrNull()
