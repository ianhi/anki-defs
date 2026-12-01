package com.ianhuntisaak.defs.core.language

import com.ianhuntisaak.defs.core.settings.LanguageSettings
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import com.ianhuntisaak.defs.core.shared.fileLanguage
import kotlinx.serialization.Serializable

private const val DECK_SEPARATOR = "::"

/** One entry of `/api/anki/languages`: a file-backed language as the client lists it. */
@Serializable
data class AvailableLanguage(
    val code: String,
    val name: String,
    val nativeName: String,
    val ttsLocale: String,
    val script: String,
)

/**
 * Turns a language code or a deck into a [LanguageDefinition]: the bundled file (exact, then base
 * code), a custom language from the settings, or the generated definition. Pure over [files] and
 * the [LanguageSettings] passed to each call; immutable, so safe to share across threads.
 * Matches `language_resolver`.
 */
class LanguageResolver(private val files: Map<String, LanguageDefinition>) {

    /**
     * The language for [code], or null when it is neither a file nor a named custom language.
     * Matches `language_resolver.known_language`.
     */
    fun known(code: String, settings: LanguageSettings): LanguageDefinition? =
        files.fileLanguage(code)
            ?: settings.customLanguage(code)?.name?.let { generatedLanguage(code, it) }

    /**
     * The language for [code]; an unknown code gets the generated definition named by the code.
     * Matches `language_resolver.resolve_language`.
     */
    fun resolve(code: String, settings: LanguageSettings): LanguageDefinition =
        known(code, settings) ?: generatedLanguage(code, code)

    /**
     * The language of [deck]: its mapping (nearest `::` ancestor), else the primary language.
     * Matches `language_resolver.language_for_deck`.
     */
    fun forDeck(deck: String, settings: LanguageSettings): LanguageDefinition =
        resolve(settings.codeForDeck(deck) ?: settings.primaryCode, settings)

    /** The primary language. Matches `language_resolver.get_default_language`. */
    fun primary(settings: LanguageSettings): LanguageDefinition = resolve(settings.primaryCode, settings)

    /** The bundled languages, as `/api/anki/languages` lists them. Matches `get_available_languages`. */
    fun available(): List<AvailableLanguage> = files.values.map {
        AvailableLanguage(
            code = it.code,
            name = it.name,
            nativeName = it.nativeName,
            ttsLocale = it.ttsLocale.takeUnless { locale -> locale.isNullOrEmpty() } ?: it.code,
            script = it.script,
        )
    }
}

/**
 * The top-level decks that hold the language of [deck], [deck]'s own root first. Every deck mapped
 * to that language contributes its root, so cards studied in any of them count as known and as
 * duplicates. Matches `language_resolver.language_root_decks`.
 */
fun LanguageSettings.languageRootDecks(deck: String): List<String> {
    val code = codeForDeck(deck) ?: primaryCode
    val own = deck.substringBefore(DECK_SEPARATOR)
    val mappedRoots = deckLanguages
        .filterValues { it == code }
        .keys
        .map { it.substringBefore(DECK_SEPARATOR) }
    return (listOf(own) + mappedRoots).filter { it.isNotEmpty() }.distinct()
}
