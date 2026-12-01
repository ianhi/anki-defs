package com.ianhuntisaak.defs.core.anki

import com.ianhuntisaak.defs.core.text.PyStr
import java.text.Normalizer

// Matches `services/headwords.py`: the one headword-field heuristic, the deck-scope and search
// builders (the only Anki search syntax in Kotlin), tokenizing and the comparison form of a word.
// Functions are added as their fixtures move off the pending list.

/**
 * The comparison form of a word: Unicode NFC, case-folded, trimmed. Every known/new comparison
 * and every lemma-cache key goes through this. Matches `headwords.normalize_word`.
 */
fun normalizeWord(text: String): String =
    PyStr.casefold(PyStr.strip(Normalizer.normalize(text, Normalizer.Form.NFC)))
