package com.ianhuntisaak.defs.core.db

import com.ianhuntisaak.defs.core.anki.normalizeWord
import com.ianhuntisaak.defs.core.reader.CachedLemmas

/**
 * What the app has learned per language code, independent of any deck: the surface to lemma map
 * (`language_lemmas`) and the surfaces that are names, not words to learn (`language_names`).
 * Matches `session.load_lemma_cache`, `add_lemmas_to_db_cache`, `load_names`, `add_names` and
 * `remove_name`, read per language. Safe to share: calls go through [Database]'s lock.
 */
class LanguageLexicon(private val db: Database) : CachedLemmas {
    /** The cached lemma of one surface (keyed by [normalizeWord]); a free read. Matches `lemma_index.cached_lemma`. */
    override suspend fun lemma(languageCode: String, surface: String): String? = db.read { conn ->
        conn.queryOne(
            "SELECT lemma FROM language_lemmas WHERE language = ? AND surface = ?",
            languageCode, normalizeWord(surface),
        ) { it.getText(0) }
    }

    /** Every persisted surface to lemma pair of [languageCode] (surfaces in [normalizeWord] form). */
    override suspend fun lemmas(languageCode: String): Map<String, String> = db.read { conn ->
        conn.query("SELECT surface, lemma FROM language_lemmas WHERE language = ?", languageCode) {
            it.getText(0) to it.getText(1)
        }.toMap()
    }

    /** Inserts or replaces surface to lemma pairs for [language]. */
    suspend fun addLemmas(language: String, lemmas: Map<String, String>) {
        if (lemmas.isEmpty()) return
        db.write { conn ->
            lemmas.forEach { (surface, lemma) ->
                conn.execute(
                    "INSERT OR REPLACE INTO language_lemmas (language, surface, lemma) VALUES (?, ?, ?)",
                    language, surface, lemma,
                )
            }
        }
    }

    /** The surfaces of [language] marked as names (flagged by the lemmatizer or by the user). */
    suspend fun names(language: String): Set<String> = db.read { conn ->
        conn.query("SELECT surface FROM language_names WHERE language = ?", language) { it.getText(0) }.toSet()
    }

    /** Marks [surfaces] as names for [language]; ones already marked are kept. */
    suspend fun addNames(language: String, surfaces: Collection<String>) {
        if (surfaces.isEmpty()) return
        db.write { conn ->
            surfaces.forEach {
                conn.execute("INSERT OR IGNORE INTO language_names (language, surface) VALUES (?, ?)", language, it)
            }
        }
    }

    suspend fun removeName(language: String, surface: String) = db.write {
        it.execute("DELETE FROM language_names WHERE language = ? AND surface = ?", language, surface)
    }
}
