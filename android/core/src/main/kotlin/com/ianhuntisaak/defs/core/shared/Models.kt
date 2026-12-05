package com.ianhuntisaak.defs.core.shared

import com.ianhuntisaak.defs.core.ClientError
import com.ianhuntisaak.defs.core.serialName
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/** What a model can do; [wire] is its name in `models.json` and in user-facing messages. */
@Serializable
enum class ModelCapability {
    @SerialName("text") Text,
    @SerialName("json") Json,
    @SerialName("vision") Vision,
    ;

    val wire: String get() = serialName()
}

/** The registry's default models; a kind's name is its key in `models.json`. */
@Serializable
enum class DefaultModelKind(val required: ModelCapability) {
    /** Chat and most text jobs. */
    @SerialName("text") Text(ModelCapability.Text),

    /** Photo and PDF reading. */
    @SerialName("vision") Vision(ModelCapability.Vision),

    /** Tiny jobs such as titles. */
    @SerialName("cheap") Cheap(ModelCapability.Text),
}

/** USD per million tokens. */
@Serializable
data class PricePerMillion(val input: Double, val output: Double)

/** The OpenRouter `reasoning` object sent with every request; thinking tokens bill as output. */
@Serializable
data class ReasoningConfig(
    val effort: String? = null,
    @SerialName("max_tokens") val maxTokens: Int? = null,
    val exclude: Boolean? = null,
    val enabled: Boolean? = null,
)

/** One registry model. A null [pricing] is unpriced, never free. */
@Serializable
data class ModelInfo(
    val id: String,
    val name: String,
    val capabilities: Set<ModelCapability>,
    val maxOutputTokens: Int,
    val pricing: PricePerMillion? = null,
    /** Null: the model's own default. */
    val reasoning: ReasoningConfig? = null,
)

/** The `models.json` file as written. */
@Serializable
private data class ModelRegistryFile(val models: List<ModelInfo>, val defaults: Map<DefaultModelKind, String>)

/**
 * Which models exist (`shared/data/models.json`, the file the client reads too). Immutable;
 * nothing else hard-codes a model id. Matches `models.parse_registry`.
 */
class ModelRegistry private constructor(
    val models: Map<String, ModelInfo>,
    val defaults: Map<DefaultModelKind, String>,
) {
    operator fun get(modelId: String): ModelInfo? = models[modelId]

    /** The default model of [kind]; every kind is present in the bundled registry. */
    fun defaultModel(kind: DefaultModelKind): String = defaults.getValue(kind)

    /**
     * Refuses a model that cannot serve [capability] with a [ModelCapabilityError]. Vision must be
     * positively known, since an image sent to a text-only model fails or is silently ignored, so
     * an unlisted id is refused. Text and JSON accept unlisted ids (any OpenRouter model may be
     * typed in; its cost is unpriced), but a listed model lacking the capability is refused.
     * [setting] names the setting that chose the model, for the message.
     * Matches `models.check_capability`.
     */
    fun requireCapability(modelId: String, capability: ModelCapability, setting: String) {
        val info = models[modelId]
        if (info == null) {
            if (capability != ModelCapability.Vision) return
            throw ModelCapabilityError(
                "The model '$modelId' (setting $setting) is not in the model registry, " +
                    "so it cannot be confirmed to read images. Choose a vision-capable model " +
                    "in Settings, e.g. ${defaults[DefaultModelKind.Vision]}.",
            )
        }
        if (capability in info.capabilities) return
        val capable = models.values.filter { capability in it.capabilities }.map { it.id }.sorted().take(3)
        throw ModelCapabilityError(
            "The model '$modelId' (setting $setting) does not support ${capability.wire}. " +
                "Choose a ${capability.wire}-capable model in Settings, e.g. ${capable.joinToString(", ")}.",
        )
    }

    companion object {
        /**
         * Parses and validates a `models.json` text; every default must name a listed model that
         * can serve its kind. Throws [IllegalArgumentException] (a `SerializationException`
         * included) for anything malformed. Matches `models.parse_registry`.
         */
        fun parse(text: String): ModelRegistry {
            val file = Json.decodeFromString<ModelRegistryFile>(text)
            val models = file.models.associateBy { it.id }
            for ((kind, id) in file.defaults) {
                val info = models[id]
                require(info != null && kind.required in info.capabilities) {
                    "default ${kind.name.lowercase()} model '$id' missing or lacks ${kind.required.wire}"
                }
            }
            return ModelRegistry(models, file.defaults)
        }
    }
}

/**
 * The configured model cannot serve the requested capability. A client error (HTTP 400) whose
 * message says what to change; never a 429, which is reserved for the breaker.
 * Matches `models.ModelCapabilityError`.
 */
class ModelCapabilityError(message: String) : ClientError(400, message)
