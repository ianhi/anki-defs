package com.ianhuntisaak.defs.core.settings

import com.ianhuntisaak.defs.core.anki.CardType
import com.ianhuntisaak.defs.core.text.numberOrNull
import com.ianhuntisaak.defs.core.tts.SpeechSettings
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.decodeFromJsonElement
import kotlinx.serialization.json.encodeToJsonElement
import kotlinx.serialization.json.jsonObject

/** Which of the vocab note type's card templates a note generates (`VocabCardTemplates` in `shared/types.ts`). */
@Serializable
data class VocabCardTemplates(val recognition: Boolean, val production: Boolean, val listening: Boolean)

/**
 * The merged settings every feature reads: defaults, then what the user stored, then the secrets.
 * Mirrors `Settings` in `shared/types.ts`, plus [apiToken], which the server owns.
 *
 * There are no Kotlin defaults: the values live in `shared/defaults/settings.json`
 * ([parseDefaults]) so every backend ships the same ones.
 */
@Serializable
data class Settings(
    val openRouterApiKey: String,
    val openRouterModel: String,
    val openRouterVisionModel: String,
    val showTransliteration: Boolean,
    val leftHanded: Boolean,
    val activeLanguage: String,
    val ankiConnectUrl: String,
    val translationPrefix: String,
    val autoDetectEnglish: Boolean,
    val aiDeckLemmatization: Boolean,
    val storyTargetKnownPct: Int,
    val storyLevel: String,
    /** Deck name to language code. */
    val deckLanguages: Map<String, String>,
    val languages: List<@Serializable(with = LenientLanguageConfigSerializer::class) LanguageConfig>,
    @Serializable(with = LenientCardTypesSerializer::class) val defaultCardTypes: List<CardType>,
    val vocabCardTemplates: VocabCardTemplates,
    val noteTypePrefix: String,
    val ttsEnabled: Boolean,
    /** Provider given to a newly added language; empty for none. */
    val ttsDefaultProvider: String,
    /** Each TTS provider's own configuration by provider id (open: every provider has its own keys). */
    val ttsProviderConfig: Map<String, JsonObject>,
    val kurdishttsApiKey: String,
    val ttsGoogleApiKey: String,
    val onboardingComplete: Boolean,
    /** The bearer token for the API; null in any view meant for the client. */
    val apiToken: String? = null,
) {
    /** The value of one secret field (empty when unset). */
    fun secret(field: SecretField): String = when (field) {
        SecretField.OpenRouterApiKey -> openRouterApiKey
        SecretField.ApiToken -> apiToken.orEmpty()
        SecretField.KurdishttsApiKey -> kurdishttsApiKey
        SecretField.TtsGoogleApiKey -> ttsGoogleApiKey
    }

    fun withSecret(field: SecretField, value: String): Settings = when (field) {
        SecretField.OpenRouterApiKey -> copy(openRouterApiKey = value)
        SecretField.ApiToken -> copy(apiToken = value)
        SecretField.KurdishttsApiKey -> copy(kurdishttsApiKey = value)
        SecretField.TtsGoogleApiKey -> copy(ttsGoogleApiKey = value)
    }

    /** The part of the settings that decides how a language is spoken. */
    val speech: SpeechSettings
        get() = SpeechSettings(languages, openRouterApiKey, ttsProviderConfig)

    /** The settings-only language rules over this settings object. */
    val languageSettings: LanguageSettings
        get() = LanguageSettings(languages, deckLanguages, activeLanguage)

    companion object {
        /** Parses `shared/defaults/settings.json`. */
        fun parseDefaults(json: String): Settings = settingsJson.decodeFromString(json)
    }
}

/**
 * A partial update: each field is null when it is not being changed. It is both the shape of a
 * client's `PUT /api/settings` and of what the settings file stores (only what was ever set, so a
 * later change of a shipped default still reaches users who never touched that setting).
 *
 * Server-owned fields (the API token) are absent, so no client can set them. Secrets appear only
 * in a client update; [withoutSecrets] is what is stored.
 */
@Serializable
data class SettingsPatch(
    val openRouterApiKey: String? = null,
    val openRouterModel: String? = null,
    val openRouterVisionModel: String? = null,
    val showTransliteration: Boolean? = null,
    val leftHanded: Boolean? = null,
    val activeLanguage: String? = null,
    val ankiConnectUrl: String? = null,
    val translationPrefix: String? = null,
    val autoDetectEnglish: Boolean? = null,
    val aiDeckLemmatization: Boolean? = null,
    /** Client input, not yet validated: [normalized] turns it into an in-range number. */
    val storyTargetKnownPct: JsonPrimitive? = null,
    val storyLevel: String? = null,
    val deckLanguages: Map<String, String>? = null,
    val languages: List<@Serializable(with = LenientLanguageConfigSerializer::class) LanguageConfig>? = null,
    @Serializable(with = LenientCardTypesSerializer::class) val defaultCardTypes: List<CardType>? = null,
    val vocabCardTemplates: VocabCardTemplates? = null,
    val noteTypePrefix: String? = null,
    val ttsEnabled: Boolean? = null,
    val ttsDefaultProvider: String? = null,
    val ttsProviderConfig: Map<String, JsonObject>? = null,
    val kurdishttsApiKey: String? = null,
    val ttsGoogleApiKey: String? = null,
    val onboardingComplete: Boolean? = null,
) {
    /** The new value for [field], or null when this patch leaves it alone. */
    fun secret(field: SecretField): String? = when (field) {
        SecretField.OpenRouterApiKey -> openRouterApiKey
        SecretField.KurdishttsApiKey -> kurdishttsApiKey
        SecretField.TtsGoogleApiKey -> ttsGoogleApiKey
        SecretField.ApiToken -> null
    }

    /** This patch without any secret: the part that may be written to the settings file. */
    fun withoutSecrets(): SettingsPatch =
        copy(openRouterApiKey = null, kurdishttsApiKey = null, ttsGoogleApiKey = null)

    /**
     * Matches `settings_base.normalize_updates`: the story percentage clamped into range (the
     * default for anything that is not a number) and an unknown story level replaced by the
     * default.
     */
    fun normalized(story: StoryLimits): SettingsPatch = copy(
        storyTargetKnownPct = storyTargetKnownPct?.let { JsonPrimitive(story.clampPercent(it.numberOrNull())) },
        storyLevel = storyLevel?.let(story::normalizeLevel),
    )
}

/** These settings with every field [patch] sets replaced. */
internal fun Settings.overlaid(patch: SettingsPatch): Settings = overlay(this, patch)

/** This patch with every field [other] sets replaced. */
internal fun SettingsPatch.overlaid(other: SettingsPatch): SettingsPatch = overlay(this, other)

/**
 * One generic overlay for both shapes: a patch encodes only the keys it sets, so adding its keys
 * over the base's replaces exactly those fields, with no per-field copy to keep in step.
 */
private inline fun <reified T> overlay(base: T, patch: SettingsPatch): T {
    val keys = settingsJson.encodeToJsonElement(base).jsonObject +
        settingsJson.encodeToJsonElement(patch).jsonObject
    return settingsJson.decodeFromJsonElement(JsonObject(keys))
}

/**
 * Matches the merge order of `SettingsService.get_settings` (no environment layer on Android):
 * [defaults], then what [stored] sets, then the [secrets] that exist.
 */
fun mergeSettings(defaults: Settings, stored: SettingsPatch, secrets: Map<SecretField, String>): Settings =
    secrets.entries.fold(defaults.overlaid(stored.withoutSecrets())) { merged, (field, value) ->
        merged.withSecret(field, value)
    }
