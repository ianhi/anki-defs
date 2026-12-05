package com.ianhuntisaak.defs.core.reader

// Matches `services/lemma_index.py`. Ported so far: reading the persisted surface to lemma cache.
// The paid lemmatize paths (`lemmatize`, `lemmatize_new_surfaces`) are still Python-only.

/**
 * The persisted dictionary form of a surface, per language code. A read is free: it never
 * lemmatizes, so a caller that holds this cannot cause a paid call. Matches `lemma_index.cached_lemma`.
 */
fun interface CachedLemmas {
    /** The cached dictionary form of [surface] in the language [languageCode], or null when it was never lemmatized. */
    suspend fun lemma(languageCode: String, surface: String): String?
}
