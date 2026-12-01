package com.ianhuntisaak.defs.core.conformance

import com.ianhuntisaak.defs.core.language.LanguageResolver
import com.ianhuntisaak.defs.core.language.generatedLanguage
import com.ianhuntisaak.defs.core.settings.LanguageSettings
import com.ianhuntisaak.defs.core.settings.SettingsPatch
import com.ianhuntisaak.defs.core.settings.settingsJson
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/** Fixture adapters for the settings-aware `language_resolver.*` functions. */
object LanguageFixtures {
    /** Python's generated definition has none of the fields only a language file carries. */
    private val fileOnlyFields = setOf("script", "knownSuffixes", "derivedSuffixes")
    private val definitionJson = Json {
        encodeDefaults = true
        explicitNulls = false
    }

    fun functions(files: () -> Map<String, LanguageDefinition>): Map<String, (JsonElement) -> JsonElement> {
        val resolver by lazy { LanguageResolver(files()) }
        return mapOf(
            "language_resolver.default_language" to { i ->
                val generated = generatedLanguage(i.text("code"), i.text("name"))
                JsonObject(definitionJson.encodeToJsonElement(LanguageDefinition.serializer(), generated).jsonObject - fileOnlyFields)
            },
            "language_resolver.known_language" to { i ->
                resolver.known(i.text("code"), i.languageSettings())?.let(::codeAndName) ?: JsonNull
            },
            "language_resolver.resolve_language" to { i ->
                codeAndName(resolver.resolve(i.text("code"), i.languageSettings()))
            },
            "language_resolver.language_for_deck" to { i ->
                codeAndName(resolver.forDeck(i.text("deck"), i.languageSettings()))
            },
        )
    }

    private fun codeAndName(language: LanguageDefinition): JsonElement = buildJsonObject {
        put("code", JsonPrimitive(language.code))
        put("name", JsonPrimitive(language.name))
    }

    private fun JsonElement.text(key: String): String = jsonObject.getValue(key).jsonPrimitive.content

    private fun JsonElement.languageSettings(): LanguageSettings {
        val s = settingsJson.decodeFromJsonElement(SettingsPatch.serializer(), jsonObject.getValue("settings"))
        return LanguageSettings(s.languages.orEmpty(), s.deckLanguages.orEmpty(), s.activeLanguage.orEmpty())
    }
}
