package com.ianhuntisaak.defs.core.settings

import com.ianhuntisaak.defs.core.text.DECK_SEPARATOR

/** The language id used when settings name none (the client has the same rule in `lib/languages.ts`). */
const val DEFAULT_LANGUAGE_CODE = "bn-IN"

/**
 * The part of the settings that decides which language a deck or a request uses. Matches the
 * settings-only functions of `language_resolver`: `code_for_deck`, `custom_language`,
 * `primary_language_code` and `chat_deck`.
 */
data class LanguageSettings(
    val languages: List<LanguageConfig>,
    val deckLanguages: Map<String, String>,
    /** The header's choice; empty or unlisted means the first language. */
    val activeLanguage: String,
) {
    /** The language mapped to [deck], else to its nearest mapped `::` ancestor, else null. */
    fun codeForDeck(deck: String): String? {
        val parts = deck.split(DECK_SEPARATOR)
        return parts.indices.reversed().firstNotNullOfOrNull { last ->
            deckLanguages[parts.take(last + 1).joinToString(DECK_SEPARATOR)]?.takeIf { it.isNotEmpty() }
        }
    }

    /** The entry for a custom language [code]; the custom flag and a name are both required. */
    fun customLanguage(code: String): LanguageConfig? =
        languages.firstOrNull { it.code == code && it.custom == true && !it.name.isNullOrEmpty() }

    /** [activeLanguage] when listed, else the first listed language, else [DEFAULT_LANGUAGE_CODE]. */
    val primaryCode: String
        get() {
            val codes = languages.map { it.code }.filter { it.isNotEmpty() }
            return activeLanguage.takeIf { it in codes } ?: codes.firstOrNull() ?: DEFAULT_LANGUAGE_CODE
        }

    /** The deck Chat adds cards to for [code] (default: the primary language); empty when unset. */
    fun chatDeck(code: String? = null): String {
        val wanted = code?.takeIf { it.isNotEmpty() } ?: primaryCode
        return languages.firstOrNull { it.code == wanted }?.chatDeck.orEmpty()
    }
}
