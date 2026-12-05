package com.ianhuntisaak.defs.core.anki

import com.ianhuntisaak.defs.core.text.DIGIT_CLASS
import com.ianhuntisaak.defs.core.text.CodePointOrder
import com.ianhuntisaak.defs.core.text.foldCase
import com.ianhuntisaak.defs.core.text.trimSpace
import com.ianhuntisaak.defs.core.text.textRegex
import com.ianhuntisaak.defs.core.text.unescapeHtml
import java.text.Normalizer

// Matches `services/headwords.py`: the one headword-field heuristic, the deck-scope and search
// builders (the only Anki search syntax in Kotlin), tokenizing and the comparison form of a word.

/** A card has left the new queue (learning, review, lapsed). */
private const val KNOWN_QUERY_SUFFIX = "-is:new"

/** Reviewed in the last 7 days. */
private const val RECENT_QUERY_SUFFIX = "rated:7"

/** A form must appear in this many distinct notes to count as known. */
const val SENTENCE_FORM_MIN_NOTES = 2

/**
 * A field whose name contains one of these holds a gloss, definition, translation or other meta
 * text, not target-language text the learner studied; words that only appear there are not known.
 * Matched case-insensitively on the name.
 */
private val DEFINITION_FIELD_MARKERS = listOf(
    "def", // Definition, NativeDefinition, bangla-def, AnswerDef
    "eng", // english, Eng_trans, English Example
    "trans", // Translation, ExampleTranslation, Transliteration
    "explan",
    "disambig",
    "note",
    "analysis",
    "distractor",
    "meaning",
    "gloss",
    "back",
)

private val CLOZE = textRegex("""(?s)\{\{c$DIGIT_CLASS+::(.*?)(?:::.*?)?\}\}""")
private val SOUND = Regex("""\[sound:[^\]]*\]""")
private val TAG = Regex("<[^>]*>")

/** Joiners keep Bangla and Persian words whole; they are format characters, not letters. */
private val JOINERS = charArrayOf('‌', '‍')

/**
 * The comparison form of a word: Unicode NFC, case-folded, trimmed. Every known/new comparison
 * and every lemma-cache key goes through this. Matches `headwords.normalize_word`.
 */
fun normalizeWord(text: String): String =
    Normalizer.normalize(text, Normalizer.Form.NFC).trimSpace().foldCase()

/** Whether the field named [name] holds definitions or translations, not studied text. Matches `headwords.is_definition_field`. */
fun isDefinitionField(name: String): Boolean {
    val lowered = name.foldCase()
    return DEFINITION_FIELD_MARKERS.any { it in lowered }
}

/** Escapes `\` and `"` for use inside a quoted Anki search term. Matches `headwords.escape_search_term`. */
fun escapeSearchTerm(text: String): String = text.replace("\\", "\\\\").replace("\"", "\\\"")

/**
 * Anki search clause for [deck] and all its descendants (`deck:NAME` alone matches only the named
 * deck; `deck:NAME::*` its descendants). Matches `headwords.deck_scope`.
 */
fun deckScope(deck: String): String {
    val escaped = escapeSearchTerm(deck)
    return "(\"deck:$escaped\" OR \"deck:$escaped::*\")"
}

/** Anki search clause for any of [decks], each with its descendants. Matches `headwords.decks_scope`. */
fun decksScope(decks: List<String>): String =
    decks.singleOrNull()?.let(::deckScope) ?: decks.joinToString(" OR ", "(", ")") { deckScope(it) }

/**
 * Notes of [decks] with a card that has left the new queue; with [recentOnly] also reviewed in the
 * last 7 days. Matches `headwords.known_query`.
 */
fun knownQuery(decks: List<String>, recentOnly: Boolean = false): String =
    listOfNotNull(decksScope(decks), KNOWN_QUERY_SUFFIX, RECENT_QUERY_SUFFIX.takeIf { recentOnly }).joinToString(" ")

/**
 * Word-field names that can hold a note's headword, in priority order: `Word` (made by this app),
 * `Front` (generic flashcards), then each root deck's name (a deck per language often names the
 * headword field after itself). Matches `headwords.headword_fields`.
 */
fun headwordFields(rootDecks: List<String>): List<String> = listOf("Word", "Front") + rootDecks

/** The note's headword, or null when no known word field has a value. Matches `headwords.headword`. */
fun NoteInfo.headword(rootDecks: List<String>): String? =
    headwordFields(rootDecks).firstNotNullOfOrNull { fields[it]?.value?.takeIf(String::isNotEmpty) }

/**
 * Anki search for notes whose headword field is [word], anywhere under [rootDecks]: the whole
 * top-level decks of the language (a word studied in `Bangla::Vocab` or `Immersion` is already
 * present when adding from `Bangla::Chat`) and the same fields [headword] reads. The one
 * duplicate-check query. Matches `headwords.word_search_query`.
 */
fun wordSearchQuery(word: String, rootDecks: List<String>): String = wordsSearchQuery(listOf(word), rootDecks)

/** Like [wordSearchQuery], matching a headword equal to any of [words]. Matches `headwords.words_search_query`. */
fun wordsSearchQuery(words: List<String>, rootDecks: List<String>): String {
    val fields = words.joinToString(" OR ") { word ->
        headwordFields(rootDecks).joinToString(" OR ") { "\"${escapeSearchTerm(it)}:${escapeSearchTerm(word)}\"" }
    }
    return "${decksScope(rootDecks)} ($fields)"
}

/** Headwords of [notes] in order, deduplicated case-insensitively (the first spelling wins). Matches `headwords.ordered_unique_headwords`. */
fun orderedUniqueHeadwords(notes: List<NoteInfo>, rootDecks: List<String>): List<String> {
    val seen = mutableSetOf<String>()
    return notes.mapNotNull { it.headword(rootDecks)?.let(String::trimSpace) }
        .filter { word -> word.isNotEmpty() && seen.add(word.foldCase()) }
}

/** What a deck's studied notes teach: headwords, plus words seen only in sentences. */
data class KnownWords(
    /** Recently reviewed first, deduplicated. */
    val headwords: List<String>,
    /** Studied sentence forms that are not headwords, most frequent first. */
    val forms: List<String>,
)

/** Plain text of a field: cloze answers kept (hints dropped), sound tags and HTML removed. Matches `headwords.field_text`. */
fun fieldText(value: String): String =
    TAG.replace(SOUND.replace(CLOZE.replace(value) { it.groupValues[1] }, " "), " ").unescapeHtml()

/**
 * Normalized (NFC, lowercased) word tokens of [text]: runs of letters and combining marks, with
 * ZWJ and ZWNJ kept inside a word. Digits and punctuation separate tokens. A Unicode-category
 * scan, because `\w` does not match combining marks and would cut Bangla words at every vowel
 * sign. Matches `headwords.tokenize`.
 */
fun tokenize(text: String): List<String> {
    val tokens = mutableListOf<String>()
    val current = StringBuilder()
    fun flush() {
        current.toString().trim(*JOINERS).takeIf { it.isNotEmpty() }?.let(tokens::add)
        current.setLength(0)
    }
    Normalizer.normalize(text, Normalizer.Form.NFC).lowercase().codePoints().forEach { cp ->
        when {
            cp.isLetterOrMark() || (current.isNotEmpty() && (cp == JOINERS[0].code || cp == JOINERS[1].code)) ->
                current.appendCodePoint(cp)
            else -> flush()
        }
    }
    flush()
    return tokens
}

private fun Int.isLetterOrMark(): Boolean = when (Character.getType(this).toByte()) {
    Character.UPPERCASE_LETTER, Character.LOWERCASE_LETTER, Character.TITLECASE_LETTER,
    Character.MODIFIER_LETTER, Character.OTHER_LETTER,
    Character.NON_SPACING_MARK, Character.COMBINING_SPACING_MARK, Character.ENCLOSING_MARK,
    -> true
    else -> false
}

/**
 * Surface forms in the text of at least [minNotes] distinct notes, most frequent first (ties
 * alphabetically, so the order is stable). Reads every field except definitions and translations
 * ([isDefinitionField]); the headword field counts, so the headword "চারখানা বই" yields বই. This
 * finds words the learner has studied only inside phrases and sentences. Pass studied notes only.
 * [skipAscii] drops all-ASCII tokens: in a non-Latin-script deck they are English glosses.
 * Free. Matches `headwords.sentence_forms`.
 */
fun sentenceForms(
    notes: List<NoteInfo>,
    minNotes: Int = SENTENCE_FORM_MIN_NOTES,
    skipAscii: Boolean = false,
): List<String> {
    val notesPerForm = notes
        .flatMap { note ->
            note.fields
                .filterKeys { !isDefinitionField(it) }
                .values
                .flatMapTo(mutableSetOf()) { tokenize(fieldText(it.value)) }
                .filter { !skipAscii || !it.isAscii() }
        }
        .groupingBy { it }
        .eachCount()
    return notesPerForm
        .filterValues { it >= minNotes }
        .entries
        .sortedWith(compareByDescending<Map.Entry<String, Int>> { it.value }.thenBy(CodePointOrder) { it.key })
        .map { it.key }
}

private fun String.isAscii(): Boolean = all { it.code < 0x80 }

/** The [notes]' headwords plus every sentence form that is not already a headword. Matches `headwords.known_vocabulary`. */
fun knownVocabulary(notes: List<NoteInfo>, rootDecks: List<String>, skipAscii: Boolean): KnownWords {
    val headwords = orderedUniqueHeadwords(notes, rootDecks)
    val have = headwords.mapTo(mutableSetOf(), ::normalizeWord)
    return KnownWords(headwords, sentenceForms(notes, skipAscii = skipAscii).filter { it !in have })
}

/** Every studied word in comparison form: the headwords (as written) and the sentence forms. Matches `headwords.studied_words`. */
fun KnownWords.studiedWords(): Set<String> =
    (headwords + forms).map { normalizeWord(fieldText(it)) }.filterTo(mutableSetOf()) { it.isNotEmpty() }
