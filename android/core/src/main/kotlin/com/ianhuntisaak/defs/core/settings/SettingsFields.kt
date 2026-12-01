package com.ianhuntisaak.defs.core.settings

import kotlinx.serialization.Serializable
import kotlinx.serialization.Transient
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlin.math.min

/** A settings field kept in the [SecretStore], never in the settings file. [key] is its name in JSON. */
enum class SecretField(val key: String) {
    OpenRouterApiKey("openRouterApiKey"),
    ApiToken("apiToken"),
    KurdishttsApiKey("kurdishttsApiKey"),
    TtsGoogleApiKey("ttsGoogleApiKey"),
}

/**
 * The field lists and masking rules of `shared/data/settings-fields.json` (parse it with [parse]).
 * Matches `settings_base` (`SECRET_FIELDS`, `VISIBLE_SECRET_FIELDS`, `SERVER_OWNED_FIELDS`,
 * `mask_key`, `is_masked`, `get_masked`, `strip_server_owned`, `strip_masked_keys`,
 * `has_new_secrets`).
 *
 * Immutable, so safe to share between threads.
 */
@Serializable
class SettingsFields(
    val secretFields: List<String>,
    val visibleSecretFields: List<String>,
    val serverOwnedFields: List<String>,
    val maskChar: String,
    val maskPrefixLength: Int,
) {
    /** The secrets a client may see (masked) and set; the rest belong to the server. */
    @Transient
    val visibleSecrets: List<SecretField> = visibleSecretFields.map { key ->
        requireNotNull(SecretField.entries.find { it.key == key }) { "unknown secret field $key" }
    }

    init {
        require(secretFields.toSet() == SecretField.entries.map { it.key }.toSet()) {
            "settings-fields.json secretFields $secretFields disagree with SecretField"
        }
        require(SecretField.ApiToken.key in serverOwnedFields) { "the API token must be server-owned" }
    }

    /** An API key for display: [maskPrefixLength] mask characters and its last four code points. */
    fun mask(key: String): String {
        if (key.isEmpty()) return ""
        val tail = min(TAIL_LENGTH, key.codePointCount(0, key.length))
        return maskChar.repeat(maskPrefixLength) + key.substring(key.offsetByCodePoints(key.length, -tail))
    }

    /** Whether [value] is a masked key as [mask] produces (a client sends it back unchanged). */
    fun isMasked(value: String): Boolean = value.startsWith(maskChar)

    /** [settings] as a client may see them: visible secrets masked, the API token removed. */
    fun masked(settings: Settings): Settings =
        visibleSecrets.fold(settings.copy(apiToken = null)) { view, field ->
            view.withSecret(field, mask(settings.secret(field)))
        }

    /** A client update without the server-owned fields. */
    fun stripServerOwned(body: JsonObject): JsonObject =
        JsonObject(body.filterKeys { it !in serverOwnedFields })

    /** A client update without masked secret values, which mean "unchanged". */
    fun stripMaskedKeys(body: JsonObject): JsonObject =
        JsonObject(body.filterNot { (key, value) -> key in visibleSecretFields && value.isMaskedString() })

    /** Whether a client update carries a non-empty value for a visible secret. */
    fun hasNewSecrets(body: JsonObject): Boolean =
        visibleSecretFields.any { key -> (body[key] as? JsonPrimitive)?.takeIf { it.isString }?.content.orEmpty().isNotEmpty() }

    /**
     * A client's `PUT /api/settings` body as a typed update, as the Python route reads it:
     * masked secrets and server-owned fields dropped. Validation of values happens on save.
     */
    fun parseUpdate(body: JsonObject): SettingsPatch =
        settingsJson.decodeFromJsonElement(SettingsPatch.serializer(), stripServerOwned(stripMaskedKeys(body)))

    private fun JsonElement.isMaskedString(): Boolean =
        this is JsonPrimitive && isString && isMasked(content)

    companion object {
        private const val TAIL_LENGTH = 4

        /** Parses `shared/data/settings-fields.json`. */
        fun parse(json: String): SettingsFields = settingsJson.decodeFromString(json)
    }
}
