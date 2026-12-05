package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.ClientError
import io.ktor.server.application.ApplicationCall
import io.ktor.server.request.receiveText
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json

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
