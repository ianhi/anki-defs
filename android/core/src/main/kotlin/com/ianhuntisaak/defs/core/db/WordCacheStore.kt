package com.ianhuntisaak.defs.core.db

/**
 * The persisted per-deck word cache (`word_cache`). Matches `session.load_word_cache`,
 * `add_word_to_db_cache` and `replace_deck_cache`. Safe to share: calls go through [Database]'s lock.
 */
class WordCacheStore(private val db: Database) {
    /** Every cached word, grouped by deck name. */
    suspend fun load(): Map<String, Set<String>> = db.read { conn ->
        conn.query("SELECT deck, word FROM word_cache") { it.getText(0) to it.getText(1) }
            .groupBy({ it.first }, { it.second })
            .mapValues { it.value.toSet() }
    }

    suspend fun add(deck: String, word: String) = db.write {
        it.execute("INSERT OR IGNORE INTO word_cache (word, deck) VALUES (?, ?)", word, deck)
    }

    /** Replaces everything cached for [deck] with [words], in one transaction. */
    suspend fun replaceDeck(deck: String, words: Set<String>) = db.write { conn ->
        conn.execute("DELETE FROM word_cache WHERE deck = ?", deck)
        words.forEach { conn.execute("INSERT OR IGNORE INTO word_cache (word, deck) VALUES (?, ?)", it, deck) }
    }
}
