package com.ianhuntisaak.defs.core.conformance

import com.ianhuntisaak.defs.core.ai.providers.ChatPayload
import com.ianhuntisaak.defs.core.ai.providers.CompletionRequest
import com.ianhuntisaak.defs.core.text.numberOrNull
import com.ianhuntisaak.defs.core.ai.providers.parseResponse
import com.ianhuntisaak.defs.core.ai.providers.toPayload
import com.ianhuntisaak.defs.core.ai.providers.wireJson
import com.ianhuntisaak.defs.core.cost.ImageInput
import com.ianhuntisaak.defs.core.cost.RawUsage
import com.ianhuntisaak.defs.core.cost.Usage
import com.ianhuntisaak.defs.core.cost.UsageAccumulator
import com.ianhuntisaak.defs.core.cost.normalizeUsage
import com.ianhuntisaak.defs.core.cost.priceTokens
import com.ianhuntisaak.defs.core.shared.DirectoryAssetSource
import com.ianhuntisaak.defs.core.shared.ModelPrices
import com.ianhuntisaak.defs.core.shared.ReasoningConfig
import com.ianhuntisaak.defs.core.shared.SharedFiles
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.longOrNull
import java.io.File
import kotlin.time.Clock

/** Fixture adapters of the gateway, OpenRouter wire format and usage functions: JSON in, typed call, JSON out. */
internal val gatewayFunctions: Map<String, (JsonElement) -> JsonElement> = mapOf(
    "providers.openrouter.build_payload" to { i ->
        val o = i.jsonObject
        val image = o["imageBase64"]?.takeUnless { it is JsonNull }?.let { ImageInput(it.jsonPrimitive.content, o["mimeType"]?.jsonPrimitive?.content ?: "image/jpeg") }
        val request = CompletionRequest(
            model = o.string("model"),
            system = o.string("systemPrompt"),
            user = o.string("userMessage"),
            maxTokens = o.getValue("maxTokens").jsonPrimitive.content.toInt(),
            jsonMode = o["jsonMode"]?.jsonPrimitive?.booleanOrNull ?: false,
            image = image,
            reasoning = o["reasoning"]?.takeUnless { it is JsonNull }?.let { wireJson.decodeFromJsonElement(ReasoningConfig.serializer(), it) },
        )
        wireJson.encodeToJsonElement(ChatPayload.serializer(), request.toPayload())
    },
    "providers.openrouter.parse_response" to { i ->
        val reply = parseResponse(i.jsonObject.getValue("reply").toString(), i.jsonObject.string("model"))
        buildJsonObject {
            put("text", JsonPrimitive(reply.text))
            put("usage", reply.usage?.let(::rawUsageJson) ?: JsonNull)
        }
    },
    "gateway.normalize_usage" to { i ->
        val raw = i.jsonObject.getValue("raw").takeUnless { it is JsonNull }?.jsonObject?.let(::rawUsage)
        val usage = normalizeUsage(raw, prices, i.jsonObject["provider"]?.jsonPrimitive?.content ?: "openrouter")
        buildJsonObject {
            put("usage", usageJson(usage))
            put("cost", usage.cost?.let(::JsonPrimitive) ?: JsonNull)
            put("priced", JsonPrimitive(usage.priced))
        }
    },
    "_utils.price_tokens" to { i ->
        val o = i.jsonObject
        prices.priceTokens(o.string("model"), o.long("inputTokens"), o.long("outputTokens"))?.let(::JsonPrimitive) ?: JsonNull
    },
    "_utils.UsageAccumulator" to { i ->
        val acc = UsageAccumulator()
        i.jsonObject.getValue("adds").let { it.jsonArray }.forEach { add ->
            acc.add((add as? JsonObject)?.takeIf { it.isNotEmpty() }?.let { usageFromJson(it) })
        }
        acc.total()?.let(::usageJson) ?: JsonNull
    },
)

private val prices: ModelPrices by lazy {
    val shared = SharedFiles.load(DirectoryAssetSource(File(System.getProperty("defs.repoRoot"))))
    ModelPrices(shared.models, Clock.System)
}

private fun JsonObject.string(key: String): String = getValue(key).jsonPrimitive.content

private fun JsonObject.long(key: String): Long = getValue(key).jsonPrimitive.content.toLong()

private fun JsonObject.longOrNull(key: String): Long? = this[key]?.jsonPrimitive?.longOrNull

/** A provider usage object as the fixtures write it; a cost that is not a number is no cost. */
private fun rawUsage(o: JsonObject) = RawUsage(
    inputTokens = o.longOrNull("inputTokens"),
    cachedInputTokens = o.longOrNull("cachedInputTokens"),
    outputTokens = o.longOrNull("outputTokens"),
    model = o["model"]?.jsonPrimitive?.contentOrNull,
    provider = o["provider"]?.jsonPrimitive?.contentOrNull,
    cost = o["cost"].numberOrNull(),
)

private fun rawUsageJson(usage: RawUsage): JsonObject = buildJsonObject {
    put("inputTokens", usage.inputTokens?.let(::JsonPrimitive) ?: JsonNull)
    put("cachedInputTokens", JsonPrimitive(usage.cachedInputTokens))
    put("outputTokens", usage.outputTokens?.let(::JsonPrimitive) ?: JsonNull)
    put("provider", JsonPrimitive(usage.provider))
    put("model", JsonPrimitive(usage.model))
    usage.cost?.let { put("cost", JsonPrimitive(it)) }
}

/** A usage dict as the accumulator fixtures add it: absent counts are 0, `priced: false` or no cost is unpriced. */
private fun usageFromJson(o: JsonObject): Usage {
    val cost = o["cost"].numberOrNull()
    val priced = o["priced"]?.jsonPrimitive?.booleanOrNull ?: (cost != null)
    return Usage(
        inputTokens = o.longOrNull("inputTokens") ?: 0,
        cachedInputTokens = o.longOrNull("cachedInputTokens") ?: 0,
        outputTokens = o.longOrNull("outputTokens") ?: 0,
        provider = o["provider"]?.jsonPrimitive?.contentOrNull.orEmpty(),
        model = o["model"]?.jsonPrimitive?.contentOrNull.orEmpty(),
        cost = cost.takeIf { priced },
    )
}

private fun usageJson(usage: Usage): JsonObject = buildJsonObject {
    put("inputTokens", JsonPrimitive(usage.inputTokens))
    put("cachedInputTokens", JsonPrimitive(usage.cachedInputTokens))
    put("outputTokens", JsonPrimitive(usage.outputTokens))
    put("provider", JsonPrimitive(usage.provider))
    put("model", JsonPrimitive(usage.model))
    put("cost", usage.cost?.let(::JsonPrimitive) ?: JsonNull)
    put("priced", JsonPrimitive(usage.priced))
}
