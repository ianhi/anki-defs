package com.ianhuntisaak.defs.core.settings

import com.ianhuntisaak.defs.core.text.stringOrNull
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject

/** The provider id whose voices depend on the configured model. */
const val OPENROUTER_TTS_PROVIDER = "openrouter"

/**
 * The OpenRouter TTS models, their voices and prices, from `shared/data/tts-models.json` (parse it with
 * [parse]). It answers which voices a language may keep under the configured model, as
 * `OpenRouterTtsProvider.allowed_voices` does for `settings_base.normalize_languages`.
 */
@Serializable
class TtsVoiceCatalog(
    /** The model used when none is configured. */
    val default: String,
    val models: List<Model>,
) {
    @Serializable
    class Model(
        val id: String,
        val name: String,
        val voices: List<String>,
        val defaultVoice: String,
        val pricePerChar: Double,
    )

    /** The highest price per character of any model: it sizes the breaker's character budget. */
    val maxPricePerChar: Double get() = models.maxOf { it.pricePerChar }

    /**
     * The voices each restricted provider offers under [providerConfig]. A provider is absent
     * when it has no restriction, or when its configured model is unknown (its voices are then
     * left alone and the provider reports the model when it is used).
     */
    fun allowedVoices(providerConfig: Map<String, JsonObject>): Map<String, List<String>> {
        val configured = providerConfig[OPENROUTER_TTS_PROVIDER]?.get("model").stringOrNull()?.ifEmpty { null }
        val model = models.firstOrNull { it.id == (configured ?: default) } ?: return emptyMap()
        return mapOf(OPENROUTER_TTS_PROVIDER to model.voices)
    }

    companion object {
        /** Parses `shared/data/tts-models.json`. */
        fun parse(json: String): TtsVoiceCatalog = settingsJson.decodeFromString(json)
    }
}
