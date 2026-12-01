package com.ianhuntisaak.defs.core.server

import io.ktor.http.ContentType
import io.ktor.http.HttpStatusCode
import io.ktor.server.application.ApplicationCall
import io.ktor.server.response.respondText
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject

/**
 * A 4xx answer decided anywhere below a route (parsing, a store refusing). Port of
 * `http_errors.ClientError`: raise it instead of returning an error body; the app-wide handler
 * in [buildServer] turns it into `{"error": message}` with its status.
 */
open class ClientError(val status: Int, override val message: String) : Exception(message)

/** The JSON encoder for every response body. */
val ResponseJson: Json = Json { encodeDefaults = true; explicitNulls = true }

suspend fun ApplicationCall.respondJson(body: JsonElement, status: HttpStatusCode = HttpStatusCode.OK) {
    respondText(ResponseJson.encodeToString(JsonElement.serializer(), body), ContentType.Application.Json, status)
}

suspend fun ApplicationCall.respondError(status: HttpStatusCode, message: String) {
    respondJson(buildJsonObject { put("error", JsonPrimitive(message)) }, status)
}
