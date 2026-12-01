package com.ianhuntisaak.defs.core.ai.providers

import com.ianhuntisaak.defs.core.cost.ApiKey
import com.ianhuntisaak.defs.core.cost.ImageInput
import com.ianhuntisaak.defs.core.cost.RawUsage
import com.ianhuntisaak.defs.core.shared.PricePerMillion
import com.ianhuntisaak.defs.core.shared.ReasoningConfig

/**
 * One billable chat completion, fully decided by the gateway (model, token limit, capability
 * checks): a provider only knows the wire format.
 */
class CompletionRequest(
    val model: String,
    val system: String,
    val user: String,
    val maxTokens: Int,
    val jsonMode: Boolean,
    val image: ImageInput?,
    val reasoning: ReasoningConfig?,
)

/** A provider's answer: the message [text] (empty when it had none) and what it reported using. */
data class CompletionReply(val text: String, val usage: RawUsage?)

/**
 * The transport to an AI provider. Only `Gateway` may use it (enforced), so every request is
 * metered. Implementations never retry, follow up or send a second request on their own.
 */
interface CompletionProvider {
    /** Sends one request; throws `AiRequestException` when it fails. */
    suspend fun complete(request: CompletionRequest, key: ApiKey): CompletionReply

    /** The provider's current list prices. Free metadata, not a completion. */
    suspend fun modelPrices(): Map<String, PricePerMillion>
}
