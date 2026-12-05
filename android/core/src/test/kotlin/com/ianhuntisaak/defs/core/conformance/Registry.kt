package com.ianhuntisaak.defs.core.conformance

import com.ianhuntisaak.defs.core.anki.normalizeWord
import com.ianhuntisaak.defs.core.cost.padded
import com.ianhuntisaak.defs.core.ClientError
import com.ianhuntisaak.defs.core.language.withoutLeadingParticle
import com.ianhuntisaak.defs.core.pdf.plannedCalls
import com.ianhuntisaak.defs.core.shared.SentenceAnalysis
import com.ianhuntisaak.defs.core.reader.autoTitle
import com.ianhuntisaak.defs.core.tooLarge
import com.ianhuntisaak.defs.core.shared.DirectoryAssetSource
import com.ianhuntisaak.defs.core.shared.ModelCapability
import com.ianhuntisaak.defs.core.shared.ModelCapabilityError
import com.ianhuntisaak.defs.core.shared.ModelPrices
import com.ianhuntisaak.defs.core.shared.ModelRegistry
import com.ianhuntisaak.defs.core.shared.PricePerMillion
import com.ianhuntisaak.defs.core.shared.ReasoningConfig
import com.ianhuntisaak.defs.core.shared.SharedFiles
import com.ianhuntisaak.defs.core.server.redactSecrets
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.double
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import java.io.File
import kotlin.time.Clock

/**
 * `"module.function"` → the Kotlin port, taking the case `input`, and the neutral error kinds. The same
 * registry as `python-server/tests/conformance/registry.py`. A function moves here from
 * `conformance-pending.json` when its port lands.
 */
object Registry {
    val functions: Map<String, (JsonElement) -> JsonElement> = mapOf<String, (JsonElement) -> JsonElement>(
        "texts_store.auto_title" to { i -> JsonPrimitive(autoTitle(i.str("content"))) },
        "pdf.planned_calls" to { i ->
            JsonPrimitive(plannedCalls(i.str("contentType"), i.str("primaryText"), i.str("glossaryText"), shared.limits.pdf.batchLines))
        },
        "_helpers.strip_article" to { i ->
            val language = shared.languages.getValue(i.str("language")).let { found ->
                i.jsonObject["skipParticles"]?.let { found.copy(sentenceAnalysis = SentenceAnalysis(it.jsonPrimitive.content)) } ?: found
            }
            language.withoutLeadingParticle(i.str("word"))?.let(::JsonPrimitive) ?: JsonNull
        },
        "headwords.normalize_word" to { i -> JsonPrimitive(normalizeWord(i.str("text"))) },
        "log_redaction.redact" to { i -> JsonPrimitive(redactSecrets(i.str("text"))) },
        // shared/ (models.py)
        "models.check_capability" to { i ->
            val capability = ModelCapability.entries.first { it.wire == i.str("capability") }
            shared.models.requireCapability(i.str("model"), capability, i.str("setting"))
            JsonNull
        },
        "models.parse_registry" to { i -> registryJson(ModelRegistry.parse(i.jsonObject.getValue("registry").toString())) },
        "models.price_per_million" to { i ->
            val prices = ModelPrices(shared.models, Clock.System)
            i.jsonObject["livePrices"]?.jsonObject?.let { live ->
                prices.update(live.mapValues { (_, pair) -> PricePerMillion(pair.jsonArray[0].jsonPrimitive.double, pair.jsonArray[1].jsonPrimitive.double) })
            }
            prices.perMillion(i.str("model"))?.let { buildJsonArray { add(JsonPrimitive(it.input)); add(JsonPrimitive(it.output)) } } ?: JsonNull
        },
        // cost: ai_circuit
        "ai_circuit.padded" to { i -> JsonPrimitive(padded(i.jsonObject.getValue("calls").jsonPrimitive.int)) },
        "ai_circuit.timeline" to ::runTimeline,
        // server/InputLimits.kt (_limits.py)
        "_limits.too_large" to { i ->
            val o = i.jsonObject
            val refusal = tooLarge(
                i.str("what"), o.getValue("size").jsonPrimitive.int, o.getValue("limit").jsonPrimitive.int,
                o["unit"]?.jsonPrimitive?.content ?: "characters",
            )
            buildJsonObject { put("error", JsonPrimitive(refusal.message)) }
        },
    ) + promptFunctions { shared } + SettingsFixtures.functions + gatewayFunctions + cardFunctions +
        LanguageFixtures.functions { shared.languages } + HeadwordsFixtures.functions +
        RequestGuardFixtures.functions + KnownCheckFixtures.functions { shared.languages } +
        GradedStoryFixtures.functions { shared.limits } + TtsFixtures.functions { shared.languages }

    /** The repo's bundled files, loaded the way the app loads them. */
    private val shared: SharedFiles by lazy {
        SharedFiles.load(DirectoryAssetSource(File(System.getProperty("defs.repoRoot"))))
    }

    /** A registry in the fixtures' (Python-shaped) JSON. */
    private fun registryJson(registry: ModelRegistry): JsonElement = buildJsonObject {
        put("models", buildJsonObject {
            registry.models.forEach { (id, m) ->
                put(id, buildJsonObject {
                    put("id", JsonPrimitive(m.id))
                    put("name", JsonPrimitive(m.name))
                    put("capabilities", buildJsonArray { m.capabilities.map { it.wire }.sorted().forEach { add(JsonPrimitive(it)) } })
                    put("max_output_tokens", JsonPrimitive(m.maxOutputTokens))
                    put("input_price", m.pricing?.let { JsonPrimitive(it.input) } ?: JsonNull)
                    put("output_price", m.pricing?.let { JsonPrimitive(it.output) } ?: JsonNull)
                    put("reasoning", m.reasoning?.let { reasoningJson.encodeToJsonElement(ReasoningConfig.serializer(), it) } ?: JsonNull)
                })
            }
        })
        put("defaults", buildJsonObject { registry.defaults.forEach { (kind, id) -> put(kind.name.lowercase(), JsonPrimitive(id)) } })
    }

    private val reasoningJson = Json { explicitNulls = false }

    private fun JsonElement.str(key: String): String = jsonObject.getValue(key).jsonPrimitive.content

    /** The result of a registered function: its value, or the neutral form of an error it raised. */
    sealed interface Outcome {
        data class Value(val value: JsonElement) : Outcome
        data class Error(val error: JsonObject) : Outcome
    }

    /**
     * Runs [fn]; the exceptions that have a neutral error kind become [Outcome.Error], any other
     * propagates. Subclasses come before their bases (`value_error` stays last).
     */
    fun run(fn: (JsonElement) -> JsonElement, input: JsonElement): Outcome =
        try {
            Outcome.Value(fn(input))
        } catch (e: ModelCapabilityError) {
            Outcome.Error(errorOf("capability_error", "message" to JsonPrimitive(e.message)))
        } catch (e: ClientError) {
            Outcome.Error(errorOf("client_error", "status" to JsonPrimitive(e.status)))
        } catch (_: IllegalArgumentException) {
            Outcome.Error(errorOf("value_error"))
        }

    private fun errorOf(kind: String, vararg extra: Pair<String, JsonElement>): JsonObject =
        buildJsonObject {
            put("kind", JsonPrimitive(kind))
            extra.forEach { (key, value) -> put(key, value) }
        }
}
