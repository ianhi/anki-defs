package com.ianhuntisaak.defs.core.anki

import com.ianhuntisaak.defs.core.settings.LanguageSettings
import com.ianhuntisaak.defs.core.shared.LanguageDefinition

/**
 * The hyphen-form speech locale of [language]: the override on its settings entry, else the
 * language's own locale, else its code. Anki's `{{tts}}` tag derives from this through
 * [toAnkiLocale]. Matches `tts.resolve_locale`.
 */
fun LanguageSettings.ttsLocale(language: LanguageDefinition): String {
    val override = languages.firstOrNull { it.code == language.code }?.ttsLocale
    return (override?.takeIf { it.isNotEmpty() } ?: language.ttsLocale?.takeIf { it.isNotEmpty() } ?: language.code)
        .replace('_', '-')
}
