package com.ianhuntisaak.defs.core.anki

import com.ianhuntisaak.defs.core.settings.LanguageSettings
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import com.ianhuntisaak.defs.core.tts.entryFor
import com.ianhuntisaak.defs.core.tts.speechLocale

/**
 * The hyphen-form speech locale of [language]: the override on its settings entry (exact code,
 * then base code), else the language's own locale, else its code. Anki's `{{tts}}` tag derives
 * from this through [toAnkiLocale]. Matches `tts.resolve_locale`.
 */
fun LanguageSettings.ttsLocale(language: LanguageDefinition): String =
    speechLocale(languages.entryFor(language.code)?.ttsLocale, language.ttsLocale, language.code)
