package com.ianhuntisaak.defs.core.settings

import com.ianhuntisaak.defs.core.text.trimSpace

/**
 * Matches `settings_base.map_language_decks`: [deckLanguages] plus each language's Chat and
 * Reader deck mapped to that language. A deck already mapped keeps its mapping.
 */
fun mapLanguageDecks(deckLanguages: Map<String, String>, languages: List<LanguageConfig>): Map<String, String> {
    val mapped = deckLanguages.toMutableMap()
    for (entry in languages.filter { it.code.isNotEmpty() }) {
        for (deck in listOf(entry.chatDeck, entry.readerDeck)) {
            if (!deck.isNullOrEmpty()) mapped.putIfAbsent(deck, entry.code)
        }
    }
    return mapped
}

/**
 * Matches `settings_base.normalize_languages`, run on every save:
 * - entries without a code are dropped and duplicate codes collapse (first wins);
 * - `ttsLocale` is hyphenated, and blank locales and decks are dropped;
 * - every [deckLanguages] value missing from [languages] is appended with [defaultProvider];
 * - each language's voices are cut to [allowedVoices] for its provider (provider id to the
 *   voices its configured model offers; a provider absent from it has no restriction).
 */
fun normalizeLanguages(
    languages: List<LanguageConfig>,
    deckLanguages: Map<String, String>,
    defaultProvider: String?,
    allowedVoices: Map<String, List<String>>,
): List<LanguageConfig> {
    val fromDecks = deckLanguages.values.filter { it.isNotEmpty() }.map {
        LanguageConfig(code = it, tts = TtsSelection(provider = defaultProvider?.ifEmpty { null }))
    }
    return (languages + fromDecks)
        .mapNotNull { it.canonical(allowedVoices) }
        .distinctBy { it.code }
}

private fun LanguageConfig.canonical(allowedVoices: Map<String, List<String>>): LanguageConfig? {
    val code = code.trimSpace().ifEmpty { return null }
    val provider = tts?.provider?.ifEmpty { null }
    val allowed = provider?.let(allowedVoices::get)
    val voices = tts?.voices.orEmpty()
        .filter { it.trimSpace().isNotEmpty() }
        .filter { allowed == null || it in allowed }
    return copy(
        code = code,
        ttsLocale = ttsLocale?.let { it.trimSpace().replace('_', '-') }?.ifEmpty { null },
        chatDeck = chatDeck?.let(String::trimSpace)?.ifEmpty { null },
        readerDeck = readerDeck?.let(String::trimSpace)?.ifEmpty { null },
        tts = TtsSelection(provider, voices),
    )
}
