package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.cards.CardPreview
import com.ianhuntisaak.defs.core.cards.NotFoundNotice
import com.ianhuntisaak.defs.core.cost.CircuitNotice
import com.ianhuntisaak.defs.core.cost.Usage
import com.ianhuntisaak.defs.core.reader.StoryNewWord
import com.ianhuntisaak.defs.core.reader.TextPage
import com.ianhuntisaak.defs.core.reader.Text as SavedText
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

/** What the cache alone decided, before any lemmatize call (`CacheCheckEvent` in `shared/events.ts`). */
@Serializable
data class CacheCheck(
    val total: Int,
    val cacheKnown: Int,
    val needingAi: Int,
    val lemmaIndexDegraded: Boolean,
    /** Calls a deck index build waits for the user to confirm; left out when none waits. */
    val indexBuildCalls: Int? = null,
)

/** The answer of the comprehensibility check (`ComprehensibilityResponse` in `shared/types.ts`). */
@Serializable
data class Comprehensibility(
    /** Unique forms checked, not counting [nameSurfaces]. */
    val total: Int,
    val knownCount: Int,
    val unknownSurfaces: List<String>,
    val nameSurfaces: List<String>,
    val newWords: List<StoryNewWord>,
    val lemmas: Map<String, String>,
    /** What the lemmatize calls cost; null when none was made. */
    val usage: TokenUsage?,
)

/**
 * One server-sent event of a stream route: `{"type": ..., "data": ...}` on the wire, mirroring
 * `ServerEvent` in `shared/events.ts`.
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

    /** The job had nothing to extract from what it was given; [data] says why. Not followed by `done`. */
    @Serializable
    @SerialName("skipped")
    data class Skipped(val data: String) : ServerEvent

    /** The stream failed; [data] is for the user. */
    @Serializable
    @SerialName("error")
    data class Error(val data: String) : ServerEvent

    /** The breaker blocked the request. Terminal. */
    @Serializable
    @SerialName("circuit_open")
    data class CircuitOpen(val data: CircuitNotice) : ServerEvent

    /** The comprehensibility check's free first pass. */
    @Serializable
    @SerialName("cache_check")
    data class CacheChecked(val data: CacheCheck) : ServerEvent

    /** One page of a Text finished reading, as saved; its content is null when the photo had no text. */
    @Serializable
    @SerialName("page_read")
    data class PageRead(val data: TextPage) : ServerEvent

    /** The story the graded reader generated, saved as a Text. */
    @Serializable
    @SerialName("story")
    data class Story(val data: SavedText) : ServerEvent

    /** The job finished: `data` is null, except for the comprehensibility check, which ends with its answer. */
    @Serializable
    @SerialName("done")
    @OptIn(ExperimentalSerializationApi::class)
    data class Done(@EncodeDefault val data: Comprehensibility? = null) : ServerEvent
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
