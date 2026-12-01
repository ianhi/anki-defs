package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.cards.CardPreview
import com.ianhuntisaak.defs.core.cards.NotFoundNotice
import com.ianhuntisaak.defs.core.cost.CircuitNotice
import com.ianhuntisaak.defs.core.cost.Usage
import kotlinx.serialization.EncodeDefault
import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/**
 * Token counts and cost of one paid call, as the client reads them (`TokenUsage` in `types.ts`).
 * An unknown price is `cost` null with [priced] false, never 0.
 */
@Serializable
data class TokenUsage(
    val inputTokens: Long,
    val cachedInputTokens: Long,
    val outputTokens: Long,
    val provider: String,
    val model: String,
    val cost: Double?,
    val priced: Boolean,
) {
    companion object {
        fun of(usage: Usage) = TokenUsage(
            inputTokens = usage.inputTokens,
            cachedInputTokens = usage.cachedInputTokens,
            outputTokens = usage.outputTokens,
            provider = usage.provider,
            model = usage.model,
            cost = usage.cost,
            priced = usage.priced,
        )
    }
}

/**
 * One server-sent event of a stream route: `{"type": ..., "data": ...}` on the wire, mirroring
 * `ServerEvent` in `shared/events.ts`. The chat stream's events are here; each further stream
 * route adds the ones it sends (the Reader's `page_read`, `story`, ...) with its port.
 */
@Serializable
sealed interface ServerEvent {
    /** What one paid call cost; sent as soon as the call is recorded. */
    @Serializable
    @SerialName("usage")
    data class Usage(val data: TokenUsage) : ServerEvent

    /** A plain-text answer (a translated sentence). */
    @Serializable
    @SerialName("text")
    data class Text(val data: String) : ServerEvent

    /** One card, ready for the user to add. */
    @Serializable
    @SerialName("card_preview")
    data class Card(val data: CardPreview) : ServerEvent

    /** The model found no card for a word: shown instead of a card, not as an error. */
    @Serializable
    @SerialName("not_found")
    data class NotFound(val data: NotFoundNotice) : ServerEvent

    /** The stream failed; [data] is for the user. */
    @Serializable
    @SerialName("error")
    data class Error(val data: String) : ServerEvent

    /** The breaker blocked the request. Terminal. */
    @Serializable
    @SerialName("circuit_open")
    data class CircuitOpen(val data: CircuitNotice) : ServerEvent

    /** The job finished (`data` is always null). */
    @Serializable
    @SerialName("done")
    @OptIn(ExperimentalSerializationApi::class)
    data class Done(@EncodeDefault val data: Nothing? = null) : ServerEvent
}

/**
 * Encodes events. A nullable field with a null default (`existingCard`, `spellingCorrection`)
 * is left out, as the client's optional fields expect; one without a default (`cost`,
 * `retryAfter`) is written as `null`.
 */
internal val eventJson = Json {
    classDiscriminator = "type"
    encodeDefaults = false
    explicitNulls = true
}

/** The SSE frame of one event: `data: <json>` and a blank line. Matches `_helpers.sse_event`. */
internal fun ServerEvent.frame(): String = "data: ${eventJson.encodeToString(ServerEvent.serializer(), this)}\n\n"
