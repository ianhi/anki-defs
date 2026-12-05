package com.ianhuntisaak.defs.core.conformance

import com.ianhuntisaak.defs.core.settings.LanguageSettings
import com.ianhuntisaak.defs.core.settings.LenientLanguageConfigSerializer
import com.ianhuntisaak.defs.core.settings.Settings
import com.ianhuntisaak.defs.core.settings.SettingsFields
import com.ianhuntisaak.defs.core.settings.SettingsPatch
import com.ianhuntisaak.defs.core.settings.StoryLimits
import com.ianhuntisaak.defs.core.settings.TtsVoiceCatalog
import com.ianhuntisaak.defs.core.text.numberOrNull
import com.ianhuntisaak.defs.core.settings.mapLanguageDecks
import com.ianhuntisaak.defs.core.settings.normalizeLanguages
import com.ianhuntisaak.defs.core.settings.settingsJson
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.builtins.MapSerializer
import kotlinx.serialization.builtins.serializer
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import java.io.File

/** Fixture adapters for `settings_base.*` and the settings-only `language_resolver.*` functions. */
object SettingsFixtures {
    private val shared = File(System.getProperty("defs.sharedDir"))
    private fun sharedText(path: String) = File(shared, path).readText()

    val fields = SettingsFields.parse(sharedText("data/settings-fields.json"))
    val story = StoryLimits.parse(sharedText("data/limits.json"))
    val ttsVoices = TtsVoiceCatalog.parse(sharedText("data/tts-models.json"))
    val defaultsText = sharedText("defaults/settings.json")
    val defaults = Settings.parseDefaults(defaultsText)

    val functions: Map<String, (JsonElement) -> JsonElement> = mapOf(
        "settings_base.normalize_languages" to { i ->
            val s = i.settings()
            val result = normalizeLanguages(
                s.languages.orEmpty(),
                s.deckLanguages.orEmpty(),
                s.ttsDefaultProvider,
                ttsVoices.allowedVoices(s.ttsProviderConfig.orEmpty()),
            )
            settingsJson.encodeToJsonElement(ListSerializer(LenientLanguageConfigSerializer), result)
        },
        "settings_base.normalize_updates" to { i ->
            val patch = settingsJson.decodeFromJsonElement(SettingsPatch.serializer(), i.field("updates"))
            settingsJson.encodeToJsonElement(SettingsPatch.serializer(), patch.normalized(story))
        },
        "settings_base.strip_masked_keys" to { i -> fields.stripMaskedKeys(i.field("updates").jsonObject) },
        "settings_base.strip_server_owned" to { i -> fields.stripServerOwned(i.field("updates").jsonObject) },
        "settings_base.has_new_secrets" to { i -> JsonPrimitive(fields.hasNewSecrets(i.field("updates").jsonObject)) },
        "settings_base.mask_key" to { i -> JsonPrimitive(fields.mask(i.field("key").text()!!)) },
        "settings_base.is_masked" to { i -> JsonPrimitive(i.field("value").text()?.let(fields::isMasked) ?: false) },
        "settings_base.get_masked" to { i -> maskedPartial(i.field("settings").jsonObject) },
        "settings_base.clamp_story_pct" to { i -> JsonPrimitive(story.clampPercent(i.field("value").numberOrNull())) },
        "settings_base.normalize_story_level" to { i -> JsonPrimitive(story.normalizeLevel(i.field("value").text())) },
        "settings_base.map_language_decks" to { i ->
            val s = i.settings()
            settingsJson.encodeToJsonElement(
                MapSerializer(String.serializer(), String.serializer()),
                mapLanguageDecks(s.deckLanguages.orEmpty(), s.languages.orEmpty()),
            )
        },
        "language_resolver.code_for_deck" to { i ->
            JsonPrimitive(i.languageSettings().codeForDeck(i.field("deck").text()!!))
        },
        "language_resolver.custom_language" to { i ->
            val entry = i.languageSettings().customLanguage(i.field("code").text()!!)
            entry?.let { settingsJson.encodeToJsonElement(LenientLanguageConfigSerializer, it) } ?: JsonNull
        },
        "language_resolver.primary_language_code" to { i -> JsonPrimitive(i.languageSettings().primaryCode) },
        "language_resolver.chat_deck" to { i ->
            JsonPrimitive(i.languageSettings().chatDeck((i.jsonObject["code"] as? JsonPrimitive)?.takeIf { it.isString }?.content))
        },
    )

    private fun JsonElement.field(key: String): JsonElement = jsonObject.getValue(key)

    /** The string value of a JSON string, null for anything else. */
    private fun JsonElement.text(): String? = (this as? JsonPrimitive)?.takeIf { it.isString }?.content

    private fun JsonElement.settings(): SettingsPatch =
        settingsJson.decodeFromJsonElement(SettingsPatch.serializer(), field("settings"))

    private fun JsonElement.languageSettings(): LanguageSettings {
        val s = settings()
        return LanguageSettings(s.languages.orEmpty(), s.deckLanguages.orEmpty(), s.activeLanguage.orEmpty())
    }

    /**
     * The fixture's settings are a partial dict. The typed view of them is complete, so this
     * lays them over the defaults and keeps in the result only the keys the case supplied plus
     * the visible secrets (a missing secret is shown as empty).
     */
    private fun maskedPartial(input: JsonObject): JsonElement {
        val supplied = JsonObject(input.filterValues { it !is JsonNull })
        val full = settingsJson.decodeFromString(JsonObject.serializer(), defaultsText) + supplied
        val view = fields.masked(settingsJson.decodeFromJsonElement(Settings.serializer(), JsonObject(full)))
        val encoded = settingsJson.encodeToJsonElement(Settings.serializer(), view).jsonObject
        return JsonObject(encoded.filterKeys { it in input.keys || fields.visibleSecretFields.any { field -> field.key == it } })
    }
}
