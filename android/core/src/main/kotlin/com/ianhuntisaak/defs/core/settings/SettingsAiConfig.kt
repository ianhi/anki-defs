package com.ianhuntisaak.defs.core.settings

import com.ianhuntisaak.defs.core.cost.AiConfig
import com.ianhuntisaak.defs.core.cost.ApiKey
import com.ianhuntisaak.defs.core.shared.DefaultModelKind

/** The gateway's view of the settings: the chosen models and the saved OpenRouter key. */
class SettingsAiConfig(private val settings: SettingsService) : AiConfig {
    override fun chosenModel(kind: DefaultModelKind): String? = with(settings.settings()) {
        when (kind) {
            DefaultModelKind.Vision -> openRouterVisionModel
            DefaultModelKind.Text, DefaultModelKind.Cheap -> openRouterModel
        }
    }

    override fun openRouterKey(): ApiKey? =
        settings.settings().openRouterApiKey.takeIf { it.isNotEmpty() }?.let(::ApiKey)
}
