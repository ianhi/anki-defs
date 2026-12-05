package com.ianhuntisaak.defs.core.language

import com.ianhuntisaak.defs.core.text.rootDeck
import com.ianhuntisaak.defs.core.settings.LanguageSettings
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import com.ianhuntisaak.defs.core.shared.fileLanguage
import kotlinx.serialization.Serializable

/** One entry of `/api/anki/languages`: a file-backed language as the client lists it. */
@Serializable
data class AvailableLanguage(
    val code: String,
    val name: String,
    val nativeName: String,
    val ttsLocale: String,
    val script: String,
)

/** A deck and its language. */
data class DeckLanguage(val deck: String, val language: LanguageDefinition)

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

    /**
     * The language for [code] when it names one, else the primary language: what a request or a
     * Text with no (or an unknown) language is rendered in. Matches `get_language_by_code(code) or
     * get_default_language()`.
     */
    fun knownOrPrimary(code: String?, settings: LanguageSettings): LanguageDefinition =
        code?.takeIf { it.isNotEmpty() }?.let { known(it, settings) } ?: resolve(settings.primaryCode, settings)

    /**
     * The deck a request targets and its language: the [requested] deck, or the chat deck when the
     * request names none (null or empty).
     */
    fun forRequestDeck(requested: String?, settings: LanguageSettings): DeckLanguage {
        val deck = requested?.takeIf { it.isNotEmpty() } ?: settings.chatDeck()
        return DeckLanguage(deck, forDeck(deck, settings))
    }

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
    val own = rootDeck(deck)
    val mappedRoots = deckLanguages
        .filterValues { it == code }
        .keys
        .map(::rootDeck)
    return (listOf(own) + mappedRoots).filter { it.isNotEmpty() }.distinct()
}
