package com.ianhuntisaak.defs.core.cost

import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.ai.providers.CompletionProvider
import com.ianhuntisaak.defs.core.ai.providers.CompletionReply
import com.ianhuntisaak.defs.core.ai.providers.CompletionRequest
import com.ianhuntisaak.defs.core.shared.PricePerMillion

/**
 * A provider that answers from [reply] and records what reached it, with no network. Each request
 * is recorded before its reply is chosen, so a call the script did not expect still shows up in
 * [requests].
 */
class ScriptedProvider(
    private val reply: suspend (CompletionRequest) -> CompletionReply = { CompletionReply("ok", PRICED) },
) : CompletionProvider {
    val requests = mutableListOf<CompletionRequest>()
    var priceRequests = 0
    var prices: Map<String, PricePerMillion> = mapOf("acme/new" to PricePerMillion(1.0, 2.0))
    var priceFailure: AiRequestException? = null

    override suspend fun complete(request: CompletionRequest, key: ApiKey): CompletionReply {
        requests += request
        return reply(request)
    }

    override suspend fun modelPrices(): Map<String, PricePerMillion> {
        priceRequests++
        priceFailure?.let { throw it }
        return prices
    }

    companion object {
        val PRICED = RawUsage(100, 0, 20, "google/gemini-3.8-flash", "openrouter", cost = 0.01)
    }
}
