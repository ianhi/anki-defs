package com.ianhuntisaak.defs.core.settings

import kotlinx.serialization.EncodeDefault
import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.JsonTransformingSerializer

/** What a language uses for speech: a provider id (null for the browser voice) and its voices. */
@OptIn(ExperimentalSerializationApi::class)
@Serializable
data class TtsSelection(
    @EncodeDefault val provider: String? = null,
    /** Voices of the provider's configured model; empty means the model's default voice. */
    @EncodeDefault val voices: List<String> = emptyList(),
)

/** One language the user studies (`LanguageEntry` in `shared/types.ts`). */
@Serializable
data class LanguageConfig(
    /** BCP-47 code; empty for an entry that has none (dropped by [normalizeLanguages]). */
    val code: String = "",
    val name: String? = null,
    /** True for a language without a `shared/languages` file. */
    val custom: Boolean? = null,
    /** Hyphen-form locale override, e.g. `es-US`. */
    val ttsLocale: String? = null,
    /** Where Chat cards for this language go. */
    val chatDeck: String? = null,
    /** Where Reader cards go; unset means [chatDeck]. */
    val readerDeck: String? = null,
    /** Absent until the entry has been through [normalizeLanguages]. */
    val tts: TtsSelection? = null,
)

/**
 * Reads a language entry the way `settings_base.normalize_languages` does, so a hand-edited
 * settings file never makes settings unreadable: a non-string code is read as its text (zero,
 * `false` and `null` mean no code), and a text field or `tts` block of the wrong type is ignored.
 */
object LenientLanguageConfigSerializer :
    JsonTransformingSerializer<LanguageConfig>(LanguageConfig.serializer()) {
    private val textFields = listOf("name", "ttsLocale", "chatDeck", "readerDeck")

    override fun transformDeserialize(element: JsonElement): JsonElement {
        if (element !is JsonObject) return element
        return JsonObject(
            element.mapNotNull { (key, value) ->
                when (key) {
                    "code" -> value.codeText()?.let { key to JsonPrimitive(it) }
                    "tts" -> (value as? JsonObject)?.let { key to it.withStringVoices() }
                    in textFields -> value.takeIf { it is JsonPrimitive && it.isString }?.let { key to it }
                    else -> key to value
                }
            }.toMap(),
        )
    }

    private fun JsonElement.codeText(): String? {
        if (this !is JsonPrimitive || this is JsonNull) return null
        return content.takeUnless { !isString && (it == "false" || it.toDoubleOrNull() == 0.0) }
    }

    private fun JsonObject.withStringVoices(): JsonObject {
        val voices = this["voices"] as? JsonArray
        val strings = voices?.filter { it is JsonPrimitive && it.isString }
        return JsonObject(filterKeys { it != "voices" } + listOfNotNull(strings?.let { "voices" to JsonArray(it) }))
    }
}
