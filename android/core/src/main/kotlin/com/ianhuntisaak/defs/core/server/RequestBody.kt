package com.ianhuntisaak.defs.core.server

import io.ktor.server.application.ApplicationCall
import io.ktor.server.request.receiveText
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.serializer
import java.util.Locale

private val requestJson = Json { ignoreUnknownKeys = true }

/**
 * The request's JSON body as [T]; a missing body reads as `{}` (every field of [T] then needs a
 * default), and one that is not JSON of that shape is a 400. Matches `request.json or {}`.
 */
suspend inline fun <reified T> ApplicationCall.receiveBody(): T = decodeBody(receiveText(), serializer<T>())

/** Decodes [text] as [T]; see [receiveBody]. */
fun <T> decodeBody(text: String, serializer: kotlinx.serialization.KSerializer<T>): T =
    try {
        requestJson.decodeFromString(serializer, text.ifBlank { "{}" })
    } catch (e: SerializationException) {
        throw ClientError(400, "Invalid request body: ${e.message?.lineSequence()?.firstOrNull().orEmpty()}")
    }

/**
 * The 400 refusal for an input over its limit, before any AI call. Matches `_limits.too_large`;
 * [size] and [limit] are in [unit].
 */
fun tooLarge(what: String, size: Int, limit: Int, unit: String = "characters"): ClientError =
    ClientError(400, "$what is too large (${"%,d".format(Locale.US, size)} $unit; the limit is ${"%,d".format(Locale.US, limit)})")
