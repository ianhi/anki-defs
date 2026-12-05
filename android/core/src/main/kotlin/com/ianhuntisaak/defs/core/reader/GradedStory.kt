package com.ianhuntisaak.defs.core.reader

import com.ianhuntisaak.defs.core.anki.KnownWords
import com.ianhuntisaak.defs.core.anki.normalizeWord
import com.ianhuntisaak.defs.core.anki.tokenize
import com.ianhuntisaak.defs.core.settings.StoryLimits
import com.ianhuntisaak.defs.core.text.CodePointOrder
import com.ianhuntisaak.defs.core.text.SPACE_CLASS
import com.ianhuntisaak.defs.core.text.codePointLength
import com.ianhuntisaak.defs.core.text.foldCase
import com.ianhuntisaak.defs.core.text.textRegex
import com.ianhuntisaak.defs.core.text.stringOrNull
import com.ianhuntisaak.defs.core.text.trimSpace
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import java.text.Normalizer

// Matches `services/graded_story.py`: the pure parts of the graded reader (the model's word list,
// paragraphs cut to a speech clip, the validated reply, the code-decided new words). No network,
// no paid call.

/**
 * A sentence end: a Latin, Bangla or Devanagari danda, Arabic or ellipsis mark, then any closing
 * quotes or brackets, then whitespace. The closers belong to the sentence.
 */
private val SENTENCE_END = textRegex("""[.!?…।॥؟]["'”’)\]]*$SPACE_CLASS+""")

/**
 * The studied words shown to the model: each once (by [normalizeWord]), NFC and trimmed, sorted by
 * that key in code point order. Sorted so the prompt is identical for the same deck state and the
 * provider's prefix cache can hit on "Try again". At most [maxWords]: when the deck is larger the
 * most recently studied headwords are kept (headwords arrive recent first, before sentence forms)
 * and the result is then sorted. Matches `graded_story.prompt_words`.
 */
fun KnownWords.promptWords(maxWords: Int): List<String> {
    val seen = HashSet<String>()
    val kept = ArrayList<Pair<String, String>>()
    for (word in headwords + forms) {
        val text = Normalizer.normalize(word.trimSpace(), Normalizer.Form.NFC)
        val key = normalizeWord(text)
        if (key.isNotEmpty() && seen.add(key)) kept += key to text
        if (kept.size >= maxWords) break
    }
    return kept.sortedWith(compareBy(CodePointOrder) { it.first }).map { it.second }
}

/**
 * [text] cut into pieces of at most [cap] code points at sentence boundaries: sentences are packed
 * greedily, and one over the cap is cut at the last space (U+0020) within the cap, or at the cap
 * when it has none. Empty for blank text. Matches `graded_story.split_paragraph`.
 */
fun splitParagraph(text: String, cap: Int): List<String> {
    val whole = text.trimSpace()
    if (whole.codePointLength() <= cap) return listOfNotNull(whole.ifEmpty { null })
    val pieces = mutableListOf<String>()
    var current = ""
    for (piece in whole.sentences()) {
        var sentence = piece.trimSpace()
        while (sentence.codePointLength() > cap) {
            val cut = sentence.cutPoint(cap)
            if (current.isNotEmpty()) {
                pieces += current
                current = ""
            }
            pieces += sentence.codePointPrefix(cut).trimSpace()
            sentence = sentence.codePointsFrom(cut).trimSpace()
        }
        if (sentence.isEmpty()) continue
        if (current.isNotEmpty() && current.codePointLength() + 1 + sentence.codePointLength() > cap) {
            pieces += current
            current = sentence
        } else {
            current = "$current $sentence".trimSpace()
        }
    }
    if (current.isNotEmpty()) pieces += current
    return pieces
}

/** [this] cut after each sentence end, every character kept. */
private fun String.sentences(): List<String> {
    val pieces = mutableListOf<String>()
    var start = 0
    for (end in SENTENCE_END.findAll(this)) {
        pieces += substring(start, end.range.last + 1)
        start = end.range.last + 1
    }
    pieces += substring(start)
    return pieces
}

/** Code points to keep of an overlong sentence: up to its last space within [cap], else [cap]. */
private fun String.cutPoint(cap: Int): Int {
    val window = offsetByCodePoints(0, cap)
    val space = lastIndexOf(' ', window - 1)
    return if (space > 0) codePointCount(0, space) else cap
}

private fun String.codePointPrefix(count: Int): String = substring(0, offsetByCodePoints(0, minOf(count, codePointLength())))

private fun String.codePointsFrom(count: Int): String = substring(offsetByCodePoints(0, count))

/** A story reply that passed validation, ready to save. */
data class CleanedStory(
    val title: String,
    val titleTranslation: String,
    /** Each fits one speech clip. */
    val paragraphs: List<String>,
    /** The model's glosses; which words are new is decided by [codeNewWords]. */
    val glosses: List<StoryNewWord>,
)

/** What a model's story reply came to. */
sealed interface StoryReading {
    data class Story(val story: CleanedStory) : StoryReading

    /** The reply has no usable story; [reason] is fit to show the user. */
    data class Unusable(val reason: String) : StoryReading
}

/**
 * Reads the model's parsed reply (null when it was not JSON even after the repair) as a story:
 * paragraphs trimmed and cut to [speakChars] and at most `maxParagraphs`, glosses trimmed and
 * deduplicated by case folding (first spelling kept) and capped at `maxNewWords`, and the title
 * defaulting to the first 40 code points of the first paragraph. Matches `graded_story.clean_story`,
 * which raises where this returns [StoryReading.Unusable].
 */
fun cleanStory(parsed: JsonElement?, limits: StoryLimits, speakChars: Int): StoryReading {
    val reply = parsed as? JsonObject ?: return StoryReading.Unusable("The model's reply was not a story. Try again.")
    val rawParagraphs = reply["paragraphs"] as? JsonArray
        ?: return StoryReading.Unusable("The model's reply had no paragraphs. Try again.")
    val paragraphs = rawParagraphs.flatMap { splitParagraph(it.stringOrNull().orEmpty(), speakChars) }
        .ifEmpty { return StoryReading.Unusable("The model returned an empty story. Try again.") }
        .take(limits.maxParagraphs)

    val seen = HashSet<String>()
    val glosses = ((reply["newWords"] as? JsonArray).orEmpty()).mapNotNull { item ->
        val entry = item as? JsonObject ?: return@mapNotNull null
        val word = entry["word"].stringOrNull().orEmpty().trimSpace()
        if (word.isNotEmpty() && seen.add(word.foldCase())) StoryNewWord(word, entry["gloss"].stringOrNull().orEmpty().trimSpace()) else null
    }.take(limits.maxNewWords)

    return StoryReading.Story(
        CleanedStory(
            title = reply["title"].stringOrNull().orEmpty().trimSpace().ifEmpty { paragraphs.first().codePointPrefix(TITLE_FALLBACK_CHARS) },
            titleTranslation = reply["titleTranslation"].stringOrNull().orEmpty().trimSpace(),
            paragraphs = paragraphs,
            glosses = glosses,
        ),
    )
}

/** A story without a title is named by this many code points of its first paragraph. */
private const val TITLE_FALLBACK_CHARS = 40

/**
 * The story's new words as code decides them, glossed from the model's [glosses]. Free: each
 * unique token of [paragraphs] is checked against [matcher] (studied words and suffix rules) and
 * [lemmas] (names, cached dictionary forms). A token with no cached form cannot be resolved without
 * a paid lemmatize, so it counts as new here; the comprehensibility check resolves it. At most
 * [maxWords]. Matches `graded_story.code_new_words`.
 */
fun codeNewWords(
    paragraphs: List<String>,
    matcher: Matcher,
    lemmas: LanguageLemmas,
    glosses: List<StoryNewWord>,
    maxWords: Int,
): List<StoryNewWord> {
    val tokens = paragraphs.flatMapTo(LinkedHashSet()) { tokenize(it) }
    val result = classify(tokens, matcher, lemmas::lemma, lemmas::isName)
    val newSurfaces = tokens.filter { it in result.unknown || it in result.pending }
    val dictionaryForms = newSurfaces.associateWith { result.unknown[it] ?: it }
    return newWords(newSurfaces, dictionaryForms, glosses).take(maxWords)
}
