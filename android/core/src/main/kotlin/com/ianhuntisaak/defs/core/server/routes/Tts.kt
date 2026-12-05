package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.ClientError
import com.ianhuntisaak.defs.core.server.receiveJson
import com.ianhuntisaak.defs.core.server.respondJson
import com.ianhuntisaak.defs.core.tts.Availability
import com.ianhuntisaak.defs.core.tts.SpeechVoice
import com.ianhuntisaak.defs.core.tts.TtsProviderInfo
import io.ktor.http.ContentType
import io.ktor.server.response.respondBytes
import io.ktor.server.routing.Route
import io.ktor.server.routing.get
import io.ktor.server.routing.post
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject

@Serializable
private class ProvidersResponse(val providers: List<TtsProviderInfo>)

/** `POST /api/tts/speak` (`SpeakRequest` in `shared/types.ts`). */
@Serializable
private class SpeakRequest(
    val text: String? = null,
    val language: String? = null,
    val seedText: String? = null,
    val voice: String? = null,
)

private const val BAD_REQUEST = 400
private const val BAD_GATEWAY = 502
private const val SERVER_ERROR = 500

/**
 * The TTS routes; matches the TTS routes of `routes/settings.py`. Only `speak` is paid, one
 * synthesis per request through the gateway (a cached clip costs nothing), never retried; a breaker
 * trip is the 429 handler's. `check`, `providers` and `voices` are free.
 */
fun Route.ttsRoutes(backend: Backend) {
    val speech = backend.speech

    get("/api/tts/check") {
        val availability = speech.check(call.request.queryParameters["provider"], call.request.queryParameters["language"])
        call.respondJson(availability.toJson())
    }

    get("/api/tts/providers") { call.respondJson(ProvidersResponse(speech.providerList)) }

    get("/api/tts/voices") {
        val provider = call.request.queryParameters["provider"].orEmpty()
        val locale = call.request.queryParameters["locale"].orEmpty()
        val model = call.request.queryParameters["model"]?.ifEmpty { null }
        val voices = if (provider.isEmpty() || locale.isEmpty()) {
            emptyList()
        } else {
            try {
                speech.voices(provider, locale, model)
            } catch (e: IllegalArgumentException) {
                throw ClientError(BAD_REQUEST, e.message.orEmpty())
            }
        }
        call.respondJson(buildJsonObject { put("voices", JsonArray(voices.map { it.toJson() })) })
    }

    post("/api/tts/speak") {
        val body = call.receiveJson<SpeakRequest>()
        val clip = try {
            aiCall(BAD_GATEWAY) { speech.speak(body.text.orEmpty(), body.language.orEmpty(), body.seedText, body.voice) }
        } catch (e: IllegalArgumentException) {
            throw ClientError(SERVER_ERROR, e.message.orEmpty())
        }
        call.respondBytes(clip.audio, ContentType.parse(clip.contentType))
    }
}

private fun Availability.toJson(): JsonObject = when (this) {
    is Availability.Yes -> buildJsonObject {
        put("available", JsonPrimitive(true))
        voiceCount?.let { put("voiceCount", JsonPrimitive(it)) }
    }
    is Availability.No -> buildJsonObject {
        put("available", JsonPrimitive(false))
        put("error", JsonPrimitive(error))
    }
}

private fun SpeechVoice.toJson(): JsonObject = buildJsonObject {
    put("id", JsonPrimitive(id))
    put("displayName", JsonPrimitive(displayName))
    put("gender", gender?.let(::JsonPrimitive) ?: JsonNull)
    put("category", JsonPrimitive(category))
    isDefault?.let { put("isDefault", JsonPrimitive(it)) }
}
