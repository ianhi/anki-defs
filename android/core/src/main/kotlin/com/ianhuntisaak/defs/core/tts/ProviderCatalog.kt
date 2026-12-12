package com.ianhuntisaak.defs.core.tts

import com.ianhuntisaak.defs.core.settings.LanguageConfig
import com.ianhuntisaak.defs.core.settings.TtsVoiceCatalog
import com.ianhuntisaak.defs.core.settings.settingsJson
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import com.ianhuntisaak.defs.core.shared.fileLanguage
import kotlinx.serialization.KSerializer
import kotlinx.serialization.Serializable
import kotlinx.serialization.SerializationException
import kotlinx.serialization.descriptors.SerialDescriptor
import kotlinx.serialization.encoding.Decoder
import kotlinx.serialization.encoding.Encoder
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonDecoder
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonEncoder
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import java.math.BigDecimal
import java.math.MathContext

/** The languages a provider serves: any (`"*"` on the wire) or an allowlist of base codes. */
@Serializable(with = SupportedLanguagesSerializer::class)
sealed interface SupportedLanguages {
    data object Any : SupportedLanguages

    data class Only(val codes: List<String>) : SupportedLanguages

    /** Whether [code] is served: itself or its base code (`es-MX` is served by `es`). */
    fun supports(code: String): Boolean = when (this) {
        Any -> true
        is Only -> code in codes || code.substringBefore('-') in codes
    }
}

private object SupportedLanguagesSerializer : KSerializer<SupportedLanguages> {
    override val descriptor: SerialDescriptor = JsonElement.serializer().descriptor

    override fun deserialize(decoder: Decoder): SupportedLanguages {
        val element = (decoder as? JsonDecoder ?: throw SerializationException("JSON only")).decodeJsonElement()
        return if (element is JsonPrimitive) SupportedLanguages.Any else SupportedLanguages.Only(element.jsonArray.map { it.jsonPrimitive.content })
    }

    override fun serialize(encoder: Encoder, value: SupportedLanguages) {
        val json = encoder as? JsonEncoder ?: throw SerializationException("JSON only")
        json.encodeJsonElement(
            when (value) {
                SupportedLanguages.Any -> JsonPrimitive("*")
                is SupportedLanguages.Only -> JsonArray(value.codes.map(::JsonPrimitive))
            },
        )
    }
}

/**
 * One provider as `GET /api/tts/providers` lists it (`TtsProviderMetadata` in `shared/types.ts`).
 * [configSchema] is the settings form's field descriptors, passed through as data.
 */
@Serializable
class TtsProviderInfo(
    val id: TtsProviderId,
    val displayName: String,
    val supportedLanguages: SupportedLanguages,
    val requiresNetwork: Boolean,
    val available: Boolean,
    val configSchema: JsonArray,
)

/** What TTS does for one language (`TtsEffective` in `shared/types.ts`): `provider` null means the browser voice, and [reason] says why. */
@Serializable
class EffectiveProvider(
    val provider: TtsProviderId?,
    val providerName: String?,
    /** USD per input character for what the provider will use now; null when it has no price table. */
    val pricePerChar: Double?,
    val voiceCount: Int,
    val reason: String?,
    val locale: String,
    val sample: String?,
)

/** How a language is spoken: by [Provider], or by the browser's voice ([BrowserVoice], with the [reason] when there is one). */
sealed interface SpeechRoute {
    data class Provider(val id: TtsProviderId) : SpeechRoute

    data class BrowserVoice(val reason: String?) : SpeechRoute
}

/** The settings that decide how a language is spoken. */
class SpeechSettings(
    val languages: List<LanguageConfig>,
    val openRouterApiKey: String,
    val providerConfig: Map<String, JsonObject>,
)

@Serializable
private class CatalogFile(val providers: List<CatalogEntry>)

@Serializable
private class CatalogEntry(
    val id: TtsProviderId,
    val displayName: String,
    val supportedLanguages: SupportedLanguages,
    val requiresNetwork: Boolean,
    val configSchema: JsonArray,
)

/** Providers this app can synthesize with; the others are listed (the settings UI shows the slot) but unavailable. */
private val AVAILABLE_PROVIDERS = setOf(TtsProviderId.Google, TtsProviderId.OpenRouter)

private const val PRICE_DIGITS = 6
private const val PER_MILLION = 1_000_000

/**
 * The registered TTS providers: the static metadata of `shared/data/tts-providers.json` (the same
 * file the Python provider classes are checked against) plus the OpenRouter model options from the model
 * catalog. Decides which provider speaks a language. Matches `tts_providers/__init__.py` and
 * `tts.resolve_provider`.
 */
class TtsProviders(catalogJson: String, private val models: TtsVoiceCatalog) {
    val all: List<TtsProviderInfo> = settingsJson.decodeFromString<CatalogFile>(catalogJson).providers.map { entry ->
        TtsProviderInfo(
            entry.id, entry.displayName, entry.supportedLanguages, entry.requiresNetwork,
            entry.id in AVAILABLE_PROVIDERS, JsonArray(entry.configSchema.map { it.jsonObject.withModelOptions() }),
        )
    }

    private val byId = all.associateBy { it.id }

    operator fun get(id: TtsProviderId): TtsProviderInfo = byId.getValue(id)

    /** The id [wire] names, or null for one this app does not know. */
    fun parse(wire: String): TtsProviderId? = TtsProviderId.fromWire(wire)

    /** The OpenRouter model id configured in [config], else the catalog default. */
    fun configuredOpenRouterModel(config: Map<String, JsonObject>): String =
        (config[OPENROUTER]?.get("model") as? JsonPrimitive)?.takeIf { it.isString }?.content?.ifEmpty { null } ?: models.default

    /** The catalog model [id]; null for an unknown one. */
    fun openRouterModel(id: String): TtsVoiceCatalog.Model? = models.models.firstOrNull { it.id == id }

    /** What the provider is called now: the configured model for OpenRouter, else its display name. */
    fun label(id: TtsProviderId, config: Map<String, JsonObject>): String =
        if (id == TtsProviderId.OpenRouter) openRouterModel(configuredOpenRouterModel(config))?.name ?: get(id).displayName else get(id).displayName

    /** USD per input character for what [id] will use now, or null when it has no price table. */
    fun pricePerChar(id: TtsProviderId, config: Map<String, JsonObject>): Double? =
        if (id == TtsProviderId.OpenRouter) openRouterModel(configuredOpenRouterModel(config))?.pricePerChar else null

    /** The voices an explicit voice request may name, or null when the provider does not restrict them. */
    fun allowedVoices(id: TtsProviderId, config: Map<String, JsonObject>): List<String>? =
        if (id == TtsProviderId.OpenRouter) openRouterModel(configuredOpenRouterModel(config))?.voices else null

    /**
     * How [code] is spoken: its language entry's own provider when that provider can serve it now,
     * else the browser voice with why not. No other provider is ever substituted.
     */
    fun route(settings: SpeechSettings, code: String?): SpeechRoute {
        if (code == null) return SpeechRoute.BrowserVoice(null)
        val wire = settings.languages.entryFor(code)?.tts?.provider
        if (wire.isNullOrEmpty()) return SpeechRoute.BrowserVoice("no provider set")
        val id = parse(wire)?.takeIf { it in AVAILABLE_PROVIDERS } ?: return SpeechRoute.BrowserVoice("$wire is not available")
        return when {
            !get(id).supportedLanguages.supports(code) ->
                SpeechRoute.BrowserVoice("${label(id, settings.providerConfig)} does not support $code")
            id == TtsProviderId.OpenRouter && settings.openRouterApiKey.isEmpty() -> SpeechRoute.BrowserVoice("no OpenRouter key")
            else -> SpeechRoute.Provider(id)
        }
    }

    /** The provider that speaks [code], or null for the browser voice. */
    fun select(settings: SpeechSettings, code: String?): TtsProviderId? = (route(settings, code) as? SpeechRoute.Provider)?.id

    /** What TTS will do for each language of the settings, by code; built on [route], so it cannot disagree with synthesis. */
    fun effective(settings: SpeechSettings, files: Map<String, LanguageDefinition>): Map<String, EffectiveProvider> =
        settings.languages.filter { it.code.isNotEmpty() }.associate { entry ->
            val code = entry.code
            val route = route(settings, code)
            val id = (route as? SpeechRoute.Provider)?.id
            code to EffectiveProvider(
                provider = id,
                providerName = id?.let { label(it, settings.providerConfig) },
                pricePerChar = id?.let { pricePerChar(it, settings.providerConfig) },
                voiceCount = if (id != null) settings.languages.voicesFor(code).size else 0,
                reason = (route as? SpeechRoute.BrowserVoice)?.reason,
                locale = resolveLocale(settings.languages, files, code),
                sample = files.fileLanguage(code)?.ttsSample,
            )
        }

    /** The field that carries `optionsFromModels` gets the catalog's models as its options and labelled choices. */
    private fun JsonObject.withModelOptions(): JsonObject {
        if (this["optionsFromModels"] == null) return this
        return JsonObject(
            filterKeys { it != "optionsFromModels" } + mapOf(
                "options" to JsonArray(models.models.map { JsonPrimitive(it.id) }),
                "optionLabels" to buildJsonObject { models.models.forEach { put(it.id, JsonPrimitive(it.optionLabel())) } },
            ),
        )
    }

    private fun TtsVoiceCatalog.Model.optionLabel(): String {
        val perMillion = BigDecimal(pricePerChar * PER_MILLION).round(MathContext(PRICE_DIGITS)).stripTrailingZeros().toPlainString()
        return "$name · \$$perMillion/M chars"
    }

    private companion object {
        const val OPENROUTER = "openrouter"
    }
}
