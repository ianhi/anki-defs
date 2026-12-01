package com.ianhuntisaak.defs.core.ai.providers

import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.cost.ApiKey
import com.ianhuntisaak.defs.core.shared.PricePerMillion
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.SerializationException
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.coroutines.executeAsync
import java.io.IOException
import java.util.concurrent.TimeUnit

/**
 * The OpenRouter transport (the only AI transport): one HTTP request per [complete], nothing
 * else. Its client never retries a failed connection, never follows a redirect and has no
 * interceptors, so a request is sent at most once. Matches `providers/openrouter.py`.
 *
 * Safe to share across coroutines. [baseUrl] is the API root, replaceable for a local test server.
 */
class OpenRouterProvider(private val baseUrl: String = API_BASE) : CompletionProvider {
    private val client = OkHttpClient.Builder()
        .retryOnConnectionFailure(false)
        .followRedirects(false)
        .followSslRedirects(false)
        .build()

    override suspend fun complete(request: CompletionRequest, key: ApiKey): CompletionReply {
        val timeout = if (request.image != null) VISION_TIMEOUT_SECONDS else TEXT_TIMEOUT_SECONDS
        val http = Request.Builder()
            .url("$baseUrl/chat/completions")
            .header("Authorization", "Bearer ${key.reveal()}")
            .post(wireJson.encodeToString(request.toPayload()).toRequestBody(JSON))
            .build()
        return send(http, timeout) { parseResponse(it, request.model) }
    }

    override suspend fun modelPrices(): Map<String, PricePerMillion> =
        send(Request.Builder().url("$baseUrl/models").build(), MODEL_LIST_TIMEOUT_SECONDS, ::parseModelPrices)

    /** Runs [http] once and parses a successful body with [parse]; any other outcome is an [AiRequestException]. */
    private suspend fun <T> send(http: Request, timeoutSeconds: Long, parse: (String) -> T): T {
        // Like httpx's timeout, it bounds connecting, writing and each wait for a read.
        val call = client.newBuilder()
            .connectTimeout(timeoutSeconds, TimeUnit.SECONDS)
            .writeTimeout(timeoutSeconds, TimeUnit.SECONDS)
            .readTimeout(timeoutSeconds, TimeUnit.SECONDS)
            .build()
            .newCall(http)
        try {
            val response = call.executeAsync()
            return withContext(Dispatchers.IO) { response.use { it.parseWith(parse) } }
        } catch (e: IOException) {
            throw AiRequestException.Unreachable(e)
        }
    }

    private fun <T> Response.parseWith(parse: (String) -> T): T {
        val text = body.string()
        if (!isSuccessful) throw AiRequestException.Rejected(code, errorDetail(text))
        return parse(text)
    }

    private companion object {
        const val API_BASE = "https://openrouter.ai/api/v1"
        const val TEXT_TIMEOUT_SECONDS = 60L
        const val VISION_TIMEOUT_SECONDS = 120L
        const val MODEL_LIST_TIMEOUT_SECONDS = 15L
        val JSON = "application/json".toMediaType()
    }
}

@Serializable
private class ErrorEnvelope(val error: JsonElement? = null)

/** The provider's own message from an error body (`error.message` or a bare `error` string), else the body text. */
private fun errorDetail(body: String): String {
    val error = try {
        wireJson.decodeFromString<ErrorEnvelope>(body).error
    } catch (_: SerializationException) {
        null
    }
    val message = when (error) {
        is JsonObject -> (error["message"] as? JsonPrimitive)?.takeIf { it.isString }?.content
        is JsonPrimitive -> error.takeIf { it.isString }?.content
        else -> null
    }
    return (message ?: body).trim()
}
