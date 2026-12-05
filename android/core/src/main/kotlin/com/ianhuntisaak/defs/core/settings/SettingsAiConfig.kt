package com.ianhuntisaak.defs.core.settings

import com.ianhuntisaak.defs.core.cost.AiConfig
import com.ianhuntisaak.defs.core.cost.AiSettings
import com.ianhuntisaak.defs.core.cost.ApiKey

/** The gateway's view of the settings: the chosen models and the saved OpenRouter key. */
class SettingsAiConfig(private val settings: SettingsService) : AiConfig {
    override suspend fun read(): AiSettings = with(settings.settings()) {
        AiSettings(
            openRouterModel,
            openRouterVisionModel,
            openRouterApiKey.takeIf { it.isNotEmpty() }?.let(::ApiKey),
            ttsGoogleApiKey.takeIf { it.isNotEmpty() }?.let(::ApiKey),
        )
    }
}
