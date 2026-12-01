package com.ianhuntisaak.defs.core.ai.providers

import com.ianhuntisaak.defs.core.cost.RawUsage
import com.ianhuntisaak.defs.core.shared.PricePerMillion
import com.ianhuntisaak.defs.core.shared.ReasoningConfig
import kotlinx.serialization.KSerializer
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.descriptors.SerialDescriptor
import kotlinx.serialization.encoding.Decoder
import kotlinx.serialization.encoding.Encoder
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.doubleOrNull
import java.math.RoundingMode

/*
 * OpenRouter's chat-completions wire format (OpenAI compatible) and nothing else.
 * Images are content parts, text part first; JSON mode is `response_format: json_object`;
 * `usage.cost` (USD) is always in the reply.
 */

internal val wireJson = Json { ignoreUnknownKeys = true; explicitNulls = false; encodeDefaults = true }

@Serializable
internal data class ChatPayload(
    val model: String,
    val messages: List<ChatMessage>,
    @SerialName("max_tokens") val maxTokens: Int,
    @SerialName("response_format") val responseFormat: ResponseFormat? = null,
    val reasoning: ReasoningConfig? = null,
)

@Serializable
internal data class ChatMessage(val role: String, val content: MessageContent)

@Serializable
internal data class ResponseFormat(val type: String = "json_object")

@Serializable
internal data class CacheControl(val type: String = "ephemeral")

@Serializable
internal data class ImageUrl(val url: String)

@Serializable
internal sealed interface ContentPart {
    @Serializable
    @SerialName("text")
    data class Text(val text: String, @SerialName("cache_control") val cacheControl: CacheControl? = null) : ContentPart

    @Serializable
    @SerialName("image_url")
    data class Image(@SerialName("image_url") val imageUrl: ImageUrl) : ContentPart
}

/** A message body: a plain string, or a list of typed parts. */
@Serializable(with = MessageContentSerializer::class)
internal sealed interface MessageContent {
    data class Plain(val text: String) : MessageContent
    data class Parts(val parts: List<ContentPart>) : MessageContent
}

internal object MessageContentSerializer : KSerializer<MessageContent> {
    private val parts = ListSerializer(ContentPart.serializer())
    override val descriptor: SerialDescriptor = JsonElement.serializer().descriptor

    override fun serialize(encoder: Encoder, value: MessageContent) = when (value) {
        is MessageContent.Plain -> encoder.encodeString(value.text)
        is MessageContent.Parts -> encoder.encodeSerializableValue(parts, value.parts)
    }

    override fun deserialize(decoder: Decoder): MessageContent = error("request bodies are only written")
}

/**
 * The JSON body of one chat completion. The system prompt is the stable prefix and carries the
 * ephemeral cache breakpoint (Gemini via OpenRouter caches only with it, past the model's minimum;
 * below it the marker is ignored at no cost). `response_format` and `reasoning` appear only when
 * set. Matches `providers.openrouter.build_payload`.
 */
internal fun CompletionRequest.toPayload(): ChatPayload {
    val userContent = if (image == null) {
        MessageContent.Plain(user)
    } else {
        MessageContent.Parts(
            listOf(
                ContentPart.Text(user),
                ContentPart.Image(ImageUrl("data:${image.mimeType};base64,${image.base64}")),
            ),
        )
    }
    return ChatPayload(
        model = model,
        messages = listOf(
            ChatMessage("system", MessageContent.Parts(listOf(ContentPart.Text(system, CacheControl())))),
            ChatMessage("user", userContent),
        ),
        maxTokens = maxTokens,
        responseFormat = ResponseFormat().takeIf { jsonMode },
        reasoning = reasoning,
    )
}

@Serializable
private data class ChatResponse(val choices: List<Choice>? = null, val usage: JsonObject? = null) {
    @Serializable
    class Choice(val message: Message? = null)

    // Content is a string, or null/parts for a refusal; only a string is read.
    @Serializable
    class Message(val content: JsonElement? = null)

    @Serializable
    class WireUsage(
        @SerialName("prompt_tokens") val promptTokens: Long? = null,
        @SerialName("completion_tokens") val completionTokens: Long? = null,
        @SerialName("prompt_tokens_details") val promptDetails: PromptDetails? = null,
        val cost: JsonElement? = null,
    )

    @Serializable
    class PromptDetails(@SerialName("cached_tokens") val cachedTokens: Long? = null)
}

/** A JSON number as a double; strings, booleans and null are not numbers. */
internal fun JsonElement?.asNumber(): Double? = (this as? JsonPrimitive)?.takeUnless { it.isString }?.doubleOrNull

/**
 * The text and usage of a chat-completions reply to a request for [model]. Text is empty unless
 * the message content is a string; usage is null when the reply has none (or an empty object).
 * Counts the provider left out stay null so they are never priced as zero; a cost that is not a
 * number is ignored. Matches `providers.openrouter.parse_response`.
 */
internal fun parseResponse(body: String, model: String): CompletionReply {
    val reply = wireJson.decodeFromString<ChatResponse>(body)
    val content = reply.choices?.firstOrNull()?.message?.content
    val text = (content as? JsonPrimitive)?.takeIf { it.isString }?.content.orEmpty()
    val usage = reply.usage?.takeIf { it.isNotEmpty() }?.let { raw ->
        val wire = wireJson.decodeFromJsonElement(ChatResponse.WireUsage.serializer(), raw)
        RawUsage(
            inputTokens = wire.promptTokens,
            cachedInputTokens = wire.promptDetails?.cachedTokens ?: 0,
            outputTokens = wire.completionTokens,
            provider = PROVIDER_ID,
            model = model,
            cost = wire.cost.asNumber(),
        )
    }
    return CompletionReply(text, usage)
}

internal const val PROVIDER_ID = "openrouter"

@Serializable
private data class ModelList(val data: List<Entry>) {
    @Serializable
    class Entry(val id: String? = null, val pricing: Pricing? = null)

    // OpenRouter sends per-token prices as decimal strings.
    @Serializable
    class Pricing(val prompt: JsonPrimitive? = null, val completion: JsonPrimitive? = null)
}

/**
 * Prices per million tokens from a model-list reply; models without both prices are left out,
 * and a negative one ("varies", for routers) too. Throws `IllegalArgumentException` when the
 * reply has no `data` list. Matches `providers.openrouter.fetch_model_prices` (the parsing).
 */
internal fun parseModelPrices(body: String): Map<String, PricePerMillion> =
    wireJson.decodeFromString<ModelList>(body).data.mapNotNull { entry ->
        val id = entry.id ?: return@mapNotNull null
        val prompt = entry.pricing?.prompt?.perMillion() ?: return@mapNotNull null
        val completion = entry.pricing.completion?.perMillion() ?: return@mapNotNull null
        id to PricePerMillion(prompt, completion)
    }.toMap()

private fun JsonPrimitive.perMillion(): Double? =
    content.toBigDecimalOrNull()?.takeIf { it.signum() >= 0 }
        ?.movePointRight(6)?.setScale(6, RoundingMode.HALF_EVEN)?.toDouble()
