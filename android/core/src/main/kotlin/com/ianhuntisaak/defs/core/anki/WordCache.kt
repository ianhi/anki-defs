package com.ianhuntisaak.defs.core.anki

import com.ianhuntisaak.defs.core.db.WordCacheStore
import com.ianhuntisaak.defs.core.language.LanguageResolver
import com.ianhuntisaak.defs.core.language.languageRootDecks
import com.ianhuntisaak.defs.core.reader.CachedLemmas
import com.ianhuntisaak.defs.core.reader.lemmasOf
import com.ianhuntisaak.defs.core.settings.LanguageSettings
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import com.ianhuntisaak.defs.core.shared.WordCacheLimits
import com.ianhuntisaak.defs.core.text.rootDeck
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.util.concurrent.ConcurrentHashMap
import kotlin.time.Clock
import kotlin.time.Instant

/**
 * Builds the lemma index of a top-level deck from its freshly read [headwords]: the paid step of a
 * refresh. Only the comprehensibility route passes one to [WordCache.refresh]; every other refresh
 * is free.
 */
fun interface DeckIndexer {
    suspend fun index(rootDeck: String, headwords: Set<String>, language: LanguageDefinition)
}

/**
 * The words of the collection, per language. Matches `word_cache.WordCache`.
 *
 * Two sets, on purpose. [cachedWords] is every note of the language's decks (duplicate detection:
 * "is this card already made?"), persisted in [store] so it survives a restart and answers while
 * Anki is unreachable. [studiedWords] is what the learner has studied (the Reader's known/new
 * decision). A language's words are the union over its top-level decks (every deck mapped to it,
 * [languageRootDecks]); each top-level deck keeps its own entry and refresh time.
 *
 * Both hold the dictionary forms already in the lemma cache ([lemmas]) for their headwords, so a
 * deck that stores inflected headwords still matches. Reading them is free; filling the cache from
 * a deck's headwords is the [DeckIndexer]'s paid work, done only when a refresh is given one.
 *
 * [fetchNotes] reads the notes of a top-level deck and its subdecks and [fetchKnown] the studied
 * vocabulary of a deck's language; both are blocking transport reads, so callers run on
 * `Dispatchers.IO`. Thread-safe: the in-memory sets are guarded by locks and refreshes of one deck
 * run one at a time, so two requests do not read (or index) the same deck twice.
 */
class WordCache(
    private val store: WordCacheStore,
    private val languages: LanguageResolver,
    private val limits: WordCacheLimits,
    private val lemmas: CachedLemmas,
    private val clock: Clock,
    private val fetchKnown: suspend (deck: String) -> KnownWords,
    private val fetchNotes: (rootDeck: String) -> List<NoteInfo>,
) {
    private val wordsLock = Mutex()
    private var words: MutableMap<String, Set<String>>? = null

    private val refreshLocks = ConcurrentHashMap<String, Mutex>()
    private val refreshedAt = ConcurrentHashMap<String, Instant>()

    /** Top-level decks whose index build was already considered by this process. */
    private val indexAttempted = ConcurrentHashMap.newKeySet<String>()

    private class Studied(val at: Instant, val words: Set<String>)

    private val studiedLock = Mutex()
    private val studied = mutableMapOf<String, Studied>()

    /**
     * Refreshes the cache of [deck]'s language, one top-level deck at a time. A deck refreshed
     * within the refresh TTL (`wordCache` limits) is skipped unless [force], or unless [indexer] is
     * given and the deck's index build was not yet attempted. A failed read ([AnkiUnavailable]), a
     * tripped breaker or a cancellation leaves the deck unstamped, so the next call tries again;
     * nothing here retries by itself.
     */
    suspend fun refresh(deck: String, settings: LanguageSettings, force: Boolean = false, indexer: DeckIndexer? = null) {
        val language = languages.forDeck(deck, settings)
        for (root in settings.languageRootDecks(deck)) {
            // Taken before the TTL check, so a refresh that waited behind another one sees its stamp.
            refreshLocks.computeIfAbsent(root) { Mutex() }.withLock {
                val needsIndex = indexer != null && root !in indexAttempted
                if (force || needsIndex || isStale(root)) {
                    replaceWords(root, fetchNotes(root), language, indexer)
                    if (indexer != null) indexAttempted += root
                    refreshedAt[root] = clock.now()
                }
            }
        }
    }

    private fun isStale(root: String): Boolean =
        refreshedAt[root]?.let { clock.now() - it >= limits.refreshTtl } ?: true

    /**
     * Headwords (lowercased) and words studied only inside sentences ([sentenceForms]) are stored;
     * the cached dictionary forms of the headwords join them in memory. [indexer] sees the headwords
     * only, never the sentence forms.
     */
    private suspend fun replaceWords(root: String, notes: List<NoteInfo>, language: LanguageDefinition, indexer: DeckIndexer?) {
        val headwords = notes.mapNotNullTo(mutableSetOf()) { it.headword(listOf(root))?.lowercase() }
        val stored = headwords + sentenceForms(notes, skipAscii = !language.isLatinScript)
        store.replaceDeck(root, stored)
        indexer?.index(root, headwords, language)
        val cached = stored + lemmas.lemmas(language.code).lemmasOf(headwords)
        withWords { it[root] = cached }
    }

    /** The lowercased words of [deck]'s language: the union over its top-level decks; empty before any refresh. */
    suspend fun cachedWords(deck: String, settings: LanguageSettings): Set<String> =
        withWords { byDeck -> settings.languageRootDecks(deck).flatMapTo(mutableSetOf()) { byDeck[it].orEmpty() } }

    /**
     * The words the learner has studied in [deck]'s language, normalized: headwords of notes with a
     * card out of the new queue, words seen in those notes' sentences, and the cached dictionary
     * forms of those headwords. Kept per language for the refresh TTL unless [force]. Free.
     * Matches `word_cache.WordCache.studied_words` and `known_check.studied_set`.
     */
    suspend fun studiedWords(deck: String, settings: LanguageSettings, force: Boolean = false): Set<String> {
        val language = languages.forDeck(deck, settings)
        return studiedLock.withLock {
            val now = clock.now()
            studied[language.code]?.takeIf { !force && now - it.at < limits.refreshTtl }?.words
                ?: fetchKnown(deck).let { known ->
                    known.studiedWords() + lemmas.lemmas(language.code).lemmasOf(known.headwords)
                }.also { studied[language.code] = Studied(now, it) }
        }
    }

    /** Adds [word] to the top-level deck of [deck] after a card was made, so the next duplicate check sees it. */
    suspend fun addWord(word: String, deck: String) {
        val root = rootDeck(deck)
        val lower = word.lowercase()
        withWords { it[root] = it[root].orEmpty() + lower }
        store.add(root, lower)
    }

    /** Runs [block] on the in-memory words, loading them from [store] on first use. */
    private suspend fun <T> withWords(block: (MutableMap<String, Set<String>>) -> T): T = wordsLock.withLock {
        block(words ?: store.load().toMutableMap().also { words = it })
    }
}
