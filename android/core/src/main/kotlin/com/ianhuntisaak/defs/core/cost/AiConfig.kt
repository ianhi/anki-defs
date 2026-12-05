package com.ianhuntisaak.defs.core.cost

import com.ianhuntisaak.defs.core.shared.DefaultModelKind

/**
 * An API key that cannot leak by accident: [toString] hides it, so logging a request, a spec or
 * an exception that holds one shows nothing. Only a provider calls [reveal], to sign a request.
 */
@JvmInline
value class ApiKey(private val value: String) {
    fun reveal(): String = value

    override fun toString() = "ApiKey(***)"
}

/** What the gateway reads from the settings for one call: the chosen models and the OpenRouter key. */
class AiSettings(
    /** `openRouterModel`; null or empty when unset. */
    private val textModel: String?,
    /** `openRouterVisionModel`; null or empty when unset. */
    private val visionModel: String?,
    /** The OpenRouter key, or null when none is configured. */
    val openRouterKey: ApiKey?,
    /** The Google Cloud Text-to-Speech key, or null when none is configured. */
    val googleTtsKey: ApiKey? = null,
) {
    /** The model the user chose for [kind]; null or empty when unset. */
    fun chosenModel(kind: DefaultModelKind): String? = when (kind) {
        DefaultModelKind.Vision -> visionModel
        DefaultModelKind.Text, DefaultModelKind.Cheap -> textModel
    }
}

/**
 * The settings the gateway reads once per call, so a change applies to the next call. Implemented
 * by the settings service; the gateway knows nothing else about settings.
 */
fun interface AiConfig {
    suspend fun read(): AiSettings
}

/** No key is configured for the provider (OpenRouter unless named); raised before the breaker is touched or anything is sent. */
class MissingApiKeyError(provider: String = "OpenRouter") : IllegalStateException("$provider API key not configured")
