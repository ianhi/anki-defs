package com.ianhuntisaak.defs.core.anki

import com.ianhuntisaak.defs.core.db.WordCacheStore
import com.ianhuntisaak.defs.core.language.LanguageResolver
import com.ianhuntisaak.defs.core.language.languageRootDecks
import com.ianhuntisaak.defs.core.settings.LanguageSettings
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.util.concurrent.ConcurrentHashMap
import kotlin.time.Clock
import kotlin.time.Duration.Companion.minutes
import kotlin.time.Instant

private val REFRESH_TTL = 5.minutes

/**
 * The words already in the collection, per top-level deck: the set duplicate detection reads
 * ("is this card already made?"), persisted in [store] so it survives a restart and answers while
 * Anki is unreachable. A language's words are the union over its top-level decks (every deck
 * mapped to it, [languageRootDecks]); each top-level deck keeps its own entry and refresh time.
 * Matches the duplicate-set part of `word_cache.WordCache`.
 *
 * Free: a refresh only reads notes through [fetchNotes] (the notes of a top-level deck and its
 * subdecks, a blocking transport read, so callers run on `Dispatchers.IO`). The studied set the
 * Reader treats as known and the paid lemma index are not here (Phase 2): they add their
 * entries to the set [refresh] stores, next to the sentence forms.
 *
 * Thread-safe: the in-memory words are guarded by one lock and refreshes of one deck run one at a
 * time, so two requests do not read the same deck twice.
 */
class WordCache(
    private val store: WordCacheStore,
    private val languages: LanguageResolver,
    private val clock: Clock,
    private val fetchNotes: (rootDeck: String) -> List<NoteInfo>,
) {
    private val wordsLock = Mutex()
    private var words: MutableMap<String, Set<String>>? = null

    private val refreshLocks = ConcurrentHashMap<String, Mutex>()
    private val refreshedAt = ConcurrentHashMap<String, Instant>()

    /**
     * Refreshes the cache of [deck]'s language, one top-level deck at a time. A deck refreshed
     * within the last 5 minutes is skipped unless [force]. A failed read ([AnkiUnavailable])
     * leaves the deck unstamped, so the next call tries again; nothing here retries by itself.
     */
    suspend fun refresh(deck: String, settings: LanguageSettings, force: Boolean = false) {
        val language = languages.forDeck(deck, settings)
        for (root in settings.languageRootDecks(deck)) {
            // Taken before the TTL check, so a refresh that waited behind another one sees its stamp.
            refreshLocks.computeIfAbsent(root) { Mutex() }.withLock {
                if (force || isStale(root)) {
                    replaceWords(root, fetchNotes(root), skipAscii = !language.isLatinScript)
                    refreshedAt[root] = clock.now()
                }
            }
        }
    }

    private fun isStale(root: String): Boolean =
        refreshedAt[root]?.let { clock.now() - it >= REFRESH_TTL } ?: true

    /** Headwords (lowercased), plus words studied only inside sentences ([sentenceForms]). */
    private suspend fun replaceWords(root: String, notes: List<NoteInfo>, skipAscii: Boolean) {
        val headwords = notes.mapNotNullTo(mutableSetOf()) { it.headword(listOf(root))?.lowercase() }
        val cached = headwords + sentenceForms(notes, skipAscii = skipAscii)
        store.replaceDeck(root, cached)
        withWords { it[root] = cached }
    }

    /** The lowercased words of [deck]'s language: the union over its top-level decks; empty before any refresh. */
    suspend fun cachedWords(deck: String, settings: LanguageSettings): Set<String> =
        withWords { byDeck -> settings.languageRootDecks(deck).flatMapTo(mutableSetOf()) { byDeck[it].orEmpty() } }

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
