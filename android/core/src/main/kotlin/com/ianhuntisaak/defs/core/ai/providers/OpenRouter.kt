package com.ianhuntisaak.defs.core.ai.providers

import com.ianhuntisaak.defs.core.cost.ApiKey
import com.ianhuntisaak.defs.core.shared.AiLimits
import com.ianhuntisaak.defs.core.shared.PricePerMillion
import kotlinx.serialization.encodeToString
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody

/**
 * The OpenRouter transport (the only AI transport): one HTTP request per [complete], nothing
 * else. It sends through [OneShotHttp], so a request is sent at most once. Matches `providers/openrouter.py`.
 *
 * Safe to share across coroutines. [baseUrl] is the API root, replaceable for a local test server.
 */
class OpenRouterProvider(private val limits: AiLimits, private val baseUrl: String = API_BASE) : CompletionProvider {
    private val http = OneShotHttp()

    override suspend fun complete(request: CompletionRequest, key: ApiKey): CompletionReply {
        val timeout = if (request.image != null) limits.visionTimeoutSeconds else limits.textTimeoutSeconds
        val http = Request.Builder()
            .url("$baseUrl/chat/completions")
            .header("Authorization", "Bearer ${key.reveal()}")
            .post(wireJson.encodeToString(request.toPayload()).toRequestBody(JSON))
            .build()
        return parseResponse(send(http, timeout), request.model)
    }

    override suspend fun modelPrices(): Map<String, PricePerMillion> =
        parseModelPrices(send(Request.Builder().url("$baseUrl/models").build(), limits.modelListTimeoutSeconds))

    private suspend fun send(request: Request, timeoutSeconds: Int): String = http.send(request, timeoutSeconds).decodeToString()

    private companion object {
        const val API_BASE = "https://openrouter.ai/api/v1"
        val JSON = "application/json".toMediaType()
    }
}
