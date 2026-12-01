package com.ianhuntisaak.defs.core.settings

import kotlinx.serialization.json.Json

/**
 * The one JSON configuration for settings: unknown keys are ignored (a settings file or a client
 * request may carry keys this build does not model), and a property equal to its default is not
 * written, so a [SettingsPatch] encodes only what it sets.
 */
internal val settingsJson = Json { ignoreUnknownKeys = true }
