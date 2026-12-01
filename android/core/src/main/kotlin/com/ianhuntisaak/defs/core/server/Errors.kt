package com.ianhuntisaak.defs.core.server

import io.ktor.http.ContentType
import io.ktor.http.HttpStatusCode
import io.ktor.server.application.ApplicationCall
import io.ktor.server.response.respondText
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json

/**
 * An error answer decided anywhere below a route (parsing, a store refusing, Anki unreachable).
 * Matches `http_errors.ClientError`: throw it instead of returning an error body; the app-wide handler
 * in [buildServer] turns it into `{"error": message}` with its status. Open so a refusal with its
 * own meaning (a model lacking a capability) can be told apart by type.
 */
open class ClientError(val status: Int, override val message: String) : Exception(message)

/** The JSON encoder for every response body. */
val responseJson: Json = Json { encodeDefaults = true; explicitNulls = true }

/** The `{"error": message}` body of every failed request. */
@Serializable
private data class ErrorBody(val error: String)

/** Answers with [body] encoded as JSON; [T] is a `@Serializable` response model. */
suspend inline fun <reified T> ApplicationCall.respondJson(body: T, status: HttpStatusCode = HttpStatusCode.OK) {
    respondText(responseJson.encodeToString(body), ContentType.Application.Json, status)
}

suspend fun ApplicationCall.respondError(status: HttpStatusCode, message: String) {
    respondJson(ErrorBody(message), status)
}
