package com.ianhuntisaak.defs.core.ai.providers

import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.text.stringOrNull
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.coroutines.executeAsync
import java.io.IOException
import java.util.concurrent.TimeUnit

/**
 * The HTTP client of every provider (`ai/providers` and `tts/providers`): one request per
 * [send], nothing else. It never retries a failed connection, never follows a redirect and has no
 * interceptors, so a request is sent at most once.
 */
internal class OneShotHttp {
    private val client = OkHttpClient.Builder()
        .retryOnConnectionFailure(false)
        .followRedirects(false)
        .followSslRedirects(false)
        .build()

    /**
     * Runs [http] once and returns the body of a successful answer; any other outcome is an
     * [AiRequestException]. The timeout bounds connecting, writing and each wait for a read, like
     * httpx's.
     */
    suspend fun send(http: Request, timeoutSeconds: Int): ByteArray {
        val call = client.newBuilder()
            .connectTimeout(timeoutSeconds.toLong(), TimeUnit.SECONDS)
            .writeTimeout(timeoutSeconds.toLong(), TimeUnit.SECONDS)
            .readTimeout(timeoutSeconds.toLong(), TimeUnit.SECONDS)
            .build()
            .newCall(http)
        try {
            val response = call.executeAsync()
            return withContext(Dispatchers.IO) {
                response.use {
                    val body = it.body.bytes()
                    if (!it.isSuccessful) throw AiRequestException.Rejected(it.code, errorDetail(body.decodeToString()))
                    body
                }
            }
        } catch (e: IOException) {
            throw AiRequestException.Unreachable(e)
        }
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
        is JsonObject -> error["message"].stringOrNull()
        is JsonPrimitive -> error.stringOrNull()
        else -> null
    }
    return (message ?: body).trim()
}
