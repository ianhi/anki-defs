package com.ianhuntisaak.defs.core.ai

import kotlinx.serialization.SerializationException
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/** A word's dictionary form and meaning; wire shape of `POST /api/chat/relemmatize`. */
@Serializable
data class Relemmatized(val lemma: String, val definition: String)

/**
 * Asks the model for [word]'s lemma with [prompt] (the system message). A reply that is not a
 * JSON object, or lacks a field, falls back to [word] itself and no definition: the user gets
 * their own word back, never an error. One paid call, never retried. Matches the call of
 * `routes/chat.relemmatize`.
 */
suspend fun Ai.relemmatize(prompt: String, word: String): Relemmatized {
    val reply = textCompletion(prompt, word).text
    val parsed = try {
        Json.parseToJsonElement(reply) as? JsonObject
    } catch (_: SerializationException) {
        null
    }
    fun field(name: String) = (parsed?.get(name) as? JsonPrimitive)?.takeIf { it.isString }?.content
    return Relemmatized(lemma = field("lemma") ?: word, definition = field("definition").orEmpty())
}
