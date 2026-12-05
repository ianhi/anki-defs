package com.ianhuntisaak.defs.core.reader

import com.ianhuntisaak.defs.core.anki.normalizeWord
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import com.ianhuntisaak.defs.core.text.CodePointOrder
import com.ianhuntisaak.defs.core.text.isMarkCodePoint
import com.ianhuntisaak.defs.core.text.isViramaCodePoint
import com.ianhuntisaak.defs.core.text.codePointLength

// Matches `services/known_check.py`: is a word one the learner has studied, by exact match or by a
// language's inflectional and derivational suffixes ([Matcher]), and which passage words are known,
// new, names or still need a lemma ([classify], [newWords]). Free and deterministic (no AI).

/** A stem left after cutting a suffix must have at least this many grapheme clusters. */
const val MIN_STEM_GRAPHEMES = 2

private const val ZERO_WIDTH_NON_JOINER = 0x200C
private const val ZERO_WIDTH_JOINER = 0x200D

/**
 * Approximate count of user-perceived characters (grapheme clusters): a combining mark, ZWJ/ZWNJ
 * or any letter following a virama joins the previous cluster, so Bangla `ক্ষ` (one conjunct) or
 * `কি` (consonant and vowel sign) count once. Matches `known_check.grapheme_count`.
 */
fun graphemeCount(text: String): Int {
    var count = 0
    var afterVirama = false
    text.codePoints().forEach { cp ->
        if (afterVirama || cp.isMarkCodePoint() || cp == ZERO_WIDTH_NON_JOINER || cp == ZERO_WIDTH_JOINER) {
            afterVirama = cp.isViramaCodePoint()
            count = maxOf(count, 1)
        } else {
            count++
            afterVirama = false
        }
    }
    return count
}

/** [listed] without its empty entries (a language that defines no list has none). Matches `known_check.language_suffixes`. */
fun usableSuffixes(listed: List<String>?): List<String> = listed.orEmpty().filter { it.isNotEmpty() }

/** How a token is known: see [Matcher.match]. */
sealed interface KnownMatch {
    /** The studied word the token is known through. */
    val word: String

    /** The token is a studied word. */
    data class Studied(override val word: String) : KnownMatch

    /** The token is the studied word [word] plus an inflectional or derivational suffix. */
    data class Suffixed(override val word: String) : KnownMatch

    /** The studied word [word] is the token plus a derivational suffix. */
    data class StemOf(override val word: String) : KnownMatch
}

/**
 * Answers "is this token known?" against a studied set and two suffix lists, everything compared
 * in the form of [normalizeWord].
 *
 * [suffixes] (inflection: case, classifier, plural) apply in one direction only: token = studied +
 * suffix. [derivedSuffixes] (derivation, e.g. `সতর্ক` / `সতর্কতা`) apply in both. The reverse
 * direction is limited to derived suffixes because a word-final letter (`র`, `ে`) would otherwise
 * "find" stems like `অজগ` in `অজগর`. Matches `known_check.Matcher`.
 */
class Matcher(
    studied: Iterable<String>,
    suffixes: Iterable<String> = emptyList(),
    derivedSuffixes: Iterable<String> = emptyList(),
) {
    /** The studied words, normalized. */
    val studied: Set<String> = studied.mapTo(HashSet(), ::normalizeWord)

    private val derived: Set<String> = derivedSuffixes.filter { it.isNotEmpty() }.mapTo(HashSet(), ::normalizeWord)

    /** Every suffix tried by [match], longest first, then by code point. */
    val suffixOrder: List<String> =
        (suffixes.filter { it.isNotEmpty() }.map(::normalizeWord) + derived).toSet()
            .sortedWith(compareByDescending<String> { it.codePointLength() }.then(CodePointOrder))

    /** Stem to a studied word equal to stem + derived suffix (the token is the shorter form). */
    private val longerByStem: Map<String, String> = buildMap {
        for (word in this@Matcher.studied.sortedWith(CodePointOrder)) {
            for (suffix in derived) {
                if (word.endsWith(suffix) && word.length > suffix.length) {
                    val stem = word.dropLast(suffix.length)
                    if (isCleanCut(stem, suffix, derived = true)) putIfAbsent(stem, word)
                }
            }
        }
    }

    /** A matcher over [studied] with [language]'s two suffix lists. Matches `known_check.matcher_for`. */
    constructor(studied: Iterable<String>, language: LanguageDefinition?) :
        this(studied, usableSuffixes(language?.knownSuffixes), usableSuffixes(language?.derivedSuffixes))

    /** How [token] is known, or null. */
    fun match(token: String): KnownMatch? {
        val t = normalizeWord(token)
        if (t in studied) return KnownMatch.Studied(t)
        for (suffix in suffixOrder) {
            if (t.endsWith(suffix) && t.length > suffix.length) {
                val stem = t.dropLast(suffix.length)
                if (stem in studied && isCleanCut(stem, suffix, suffix in derived)) return KnownMatch.Suffixed(stem)
            }
        }
        return longerByStem[t]?.let(KnownMatch::StemOf)
    }

    fun isKnown(token: String): Boolean = match(token) != null
}

/**
 * Whether [stem] is a sound stem to take [suffix] off: never in a multi-word entry (no space),
 * never leaving a stem that ends in a virama (that would cut through a conjunct: `মিষ্টি` is not
 * `মিষ্` + `টি`), and at least [MIN_STEM_GRAPHEMES] clusters. A [derived] suffix must also start
 * with a letter, not a combining mark, and leave a stem that ends in a letter (a stem ending in a
 * vowel sign, like `কলকা` from `কলকাতা`, is a word-internal cut). Inflectional vowel-sign
 * suffixes such as `ে` do start with a mark and are allowed. Matches `known_check._clean_cut`.
 */
private fun isCleanCut(stem: String, suffix: String, derived: Boolean): Boolean {
    if (' ' in stem || (stem.codePointBefore(stem.length)).isViramaCodePoint()) return false
    if (derived && ((suffix.codePointAt(0)).isMarkCodePoint() || (stem.codePointBefore(stem.length)).isMarkCodePoint())) return false
    return graphemeCount(stem) >= MIN_STEM_GRAPHEMES
}

/**
 * The outcome of [classify] for a set of surfaces, each map and list in input order.
 *
 * @property known surface to its dictionary form, for words the learner has studied
 * @property unknown surface to its dictionary form, for resolved words that are new
 * @property pending surfaces with no cached dictionary form: a lemmatize would decide
 * @property names surfaces that are names or ignored: neither known nor new
 */
data class Classified(
    val known: Map<String, String>,
    val unknown: Map<String, String>,
    val pending: List<String>,
    val names: List<String>,
)

/**
 * Sorts [surfaces] into known, new, name and needs-lemmatize without any AI.
 *
 * A surface [matcher] knows is its own dictionary form, or the studied stem it was built from when
 * it is an inflection. A name ([isName]) is set aside before any lemma lookup, so it is never
 * pending. Otherwise [lemmaFor] (the lemma cache; null when never lemmatized) decides the same
 * way, and a surface with no lemma is pending. Matches `known_check.classify`.
 */
fun classify(
    surfaces: Iterable<String>,
    matcher: Matcher,
    lemmaFor: (String) -> String?,
    isName: (String) -> Boolean = { false },
): Classified {
    val known = LinkedHashMap<String, String>()
    val unknown = LinkedHashMap<String, String>()
    val pending = mutableListOf<String>()
    val names = mutableListOf<String>()
    for (surface in surfaces) {
        val hit = matcher.match(surface)
        when {
            hit != null -> known[surface] = if (hit is KnownMatch.Suffixed) hit.word else surface
            isName(surface) -> names += surface
            else -> when (val lemma = lemmaFor(surface)) {
                null -> pending += surface
                else -> (if (matcher.isKnown(lemma)) known else unknown)[surface] = lemma
            }
        }
    }
    return Classified(known, unknown, pending, names)
}

/** Two words may differ by at most this many code points for one to be a gloss stem of the other. */
private const val GLOSS_STEM_SLACK = 4

/** Whether the shorter of [a] and [b] is a stem of the other (see [GLOSS_STEM_SLACK]). */
private fun related(a: String, b: String): Boolean {
    val (short, long) = if (b.codePointLength() < a.codePointLength()) b to a else a to b
    return long.startsWith(short) &&
        long.codePointLength() - short.codePointLength() <= GLOSS_STEM_SLACK &&
        graphemeCount(short) >= MIN_STEM_GRAPHEMES
}

/**
 * The new words among [surfaces], one entry per dictionary form, in order. A word is the surface's
 * dictionary form from [lemmas] (the surface itself when it has none). [glosses] only supplies the
 * gloss text (the model's, or an earlier result; the first non-empty gloss for a word wins),
 * matched on the word or the surface exactly, else on a shared stem. A word with no gloss is still
 * listed, with an empty gloss. Matches `known_check.new_words`.
 */
fun newWords(
    surfaces: Iterable<String>,
    lemmas: Map<String, String>,
    glosses: Iterable<StoryNewWord>,
): List<StoryNewWord> {
    val glossByWord = LinkedHashMap<String, String>()
    for ((word, gloss) in glosses) {
        if (word.isNotEmpty() && gloss.isNotEmpty()) glossByWord.putIfAbsent(normalizeWord(word), gloss)
    }
    val seen = HashSet<String>()
    return buildList {
        for (surface in surfaces) {
            val word = lemmas[surface]?.takeIf { it.isNotEmpty() } ?: surface
            val key = normalizeWord(word)
            if (!seen.add(key)) continue
            val surfaceKey = normalizeWord(surface)
            val gloss = glossByWord[key] ?: glossByWord[surfaceKey]
                ?: glossByWord.entries.firstOrNull { (k, _) -> related(k, key) || related(k, surfaceKey) }?.value
                ?: ""
            add(StoryNewWord(word, gloss))
        }
    }
}
