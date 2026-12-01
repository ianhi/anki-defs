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

/**
 * The settings the gateway reads on every call, so a change applies to the next call. Implemented
 * by the settings service; the gateway knows nothing else about settings.
 */
interface AiConfig {
    /**
     * The model the user chose for [kind] (`openRouterModel` for [DefaultModelKind.Text],
     * `openRouterVisionModel` for [DefaultModelKind.Vision]); null or empty when unset.
     */
    fun chosenModel(kind: DefaultModelKind): String?

    /** The OpenRouter key, or null when none is configured. */
    fun openRouterKey(): ApiKey?
}

/** No OpenRouter key is configured; raised before the breaker is touched or anything is sent. */
class MissingApiKeyError : IllegalStateException("OpenRouter API key not configured")
