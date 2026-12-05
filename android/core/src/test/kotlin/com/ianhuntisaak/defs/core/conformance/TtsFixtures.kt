package com.ianhuntisaak.defs.core.conformance

import com.ianhuntisaak.defs.core.settings.LanguageConfig
import com.ianhuntisaak.defs.core.settings.LenientLanguageConfigSerializer
import com.ianhuntisaak.defs.core.settings.SettingsPatch
import com.ianhuntisaak.defs.core.settings.TtsVoiceCatalog
import com.ianhuntisaak.defs.core.settings.settingsJson
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import com.ianhuntisaak.defs.core.tts.SpeechSettings
import com.ianhuntisaak.defs.core.tts.TtsProviders
import com.ianhuntisaak.defs.core.tts.entryFor
import com.ianhuntisaak.defs.core.tts.pickVoice
import com.ianhuntisaak.defs.core.tts.resolveLocale
import com.ianhuntisaak.defs.core.tts.spokenText
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import java.io.File

/** Fixture adapters for the pure `tts.*` functions; the settings are partial, as the fixtures write them. */
object TtsFixtures {
    private val shared = File(System.getProperty("defs.sharedDir"))
    private val providers = TtsProviders(
        File(shared, "data/tts-providers.json").readText(),
        TtsVoiceCatalog.parse(File(shared, "data/tts-models.json").readText()),
    )
    private val entryJson = Json { explicitNulls = false }

    fun functions(files: () -> Map<String, LanguageDefinition>): Map<String, (JsonElement) -> JsonElement> = mapOf(
        "tts.spoken_text" to { i -> JsonPrimitive(spokenText(i.text("text"))) },
        "tts.language_entry" to { i ->
            val entry = i.languages().entryFor(i.nullableText("code"))
            entry?.let { entryJson.encodeToJsonElement(LanguageConfig.serializer(), it) } ?: JsonNull
        },
        "tts.pick_voice" to { i ->
            val seed = i.jsonObject["seed"]?.jsonPrimitive?.content ?: ""
            i.languages().pickVoice(i.text("languageCode"), seed)?.let(::JsonPrimitive) ?: JsonNull
        },
        "tts.resolve_locale" to { i -> JsonPrimitive(resolveLocale(i.languages(), files(), i.text("code"))) },
        "tts.select_provider_id" to { i ->
            val settings = i.patch()
            val speech = SpeechSettings(i.languages(), settings.openRouterApiKey.orEmpty(), settings.ttsProviderConfig.orEmpty())
            providers.select(speech, i.nullableText("languageCode"))?.let { JsonPrimitive(it.wire) } ?: JsonNull
        },
    )

    private fun JsonElement.text(key: String): String = jsonObject.getValue(key).jsonPrimitive.content

    private fun JsonElement.nullableText(key: String): String? = jsonObject.getValue(key).let { (it as? JsonPrimitive)?.takeIf { p -> p !is JsonNull }?.content }

    /** The settings' `languages`, as a stored settings file is read: an entry that is not an object is not an entry. */
    private fun JsonElement.languages(): List<LanguageConfig> {
        val raw = jsonObject.getValue("settings").jsonObject["languages"] as? JsonArray ?: return emptyList()
        return raw.filterIsInstance<JsonObject>().map { settingsJson.decodeFromJsonElement(LenientLanguageConfigSerializer, it) }
    }

    private fun JsonElement.patch(): SettingsPatch {
        val settings = jsonObject.getValue("settings").jsonObject
        return settingsJson.decodeFromJsonElement(SettingsPatch.serializer(), JsonObject(settings - "languages"))
    }
}
