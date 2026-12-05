package com.ianhuntisaak.defs.core.anki

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope

/**
 * The notes already in [deck]'s language for each of [words], looked up [parallelism] at a time
 * (`chat.maxParallelLookups`). Free: a duplicate check reads Anki and never calls the AI. Matches
 * `_helpers.check_words_parallel`.
 */
suspend fun AnkiEngine.searchWords(words: List<String>, deck: String, parallelism: Int): Map<String, NoteInfo?> = coroutineScope {
    val lookups = Dispatchers.IO.limitedParallelism(parallelism)
    words.distinct().map { word -> async(lookups) { word to searchWord(word, deck) } }.awaitAll().toMap()
}
