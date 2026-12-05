package com.ianhuntisaak.defs.core.anki

import com.ianhuntisaak.defs.core.db.WordCacheStore
import com.ianhuntisaak.defs.core.language.LanguageResolver
import com.ianhuntisaak.defs.core.language.languageRootDecks
import com.ianhuntisaak.defs.core.reader.CachedLemmas
import com.ianhuntisaak.defs.core.reader.KnownMatch
import com.ianhuntisaak.defs.core.reader.Matcher
import com.ianhuntisaak.defs.core.reader.usableSuffixes
import com.ianhuntisaak.defs.core.settings.LanguageSettings
import com.ianhuntisaak.defs.core.settings.Settings
import com.ianhuntisaak.defs.core.shared.WordCacheLimits
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import kotlinx.serialization.Serializable
import kotlin.time.Clock

/** Notes this app created carry this tag, so the user can find them in the browser. */
const val AUTO_GENERATED_TAG = "auto-generated"

/** `GET /api/anki/status` body. */
@Serializable
data class AnkiStatus(val connected: Boolean)

/** A card added to Anki. */
@Serializable
data class CreatedCard(val noteId: Long, val modelName: String)

/**
 * The audio of one note: the `[sound:file.mp3]` reference for a text, or null when it could not be
 * made (that field stays empty). Every note gets its own, so the voice is chosen once per note.
 */
fun interface NoteAudio {
    suspend fun clip(text: String): String?
}

/**
 * Makes a note's audio ([NoteAudio]) for [language] spoken with [ttsLocale]: it saves each clip with
 * `saveMedia`, which returns the stored name the reference must use. This is where a paid TTS call
 * goes, through the gateway; an implementation does not retry, and lets a tripped breaker propagate.
 */
fun interface AudioClips {
    fun forNote(
        settings: Settings,
        language: LanguageDefinition,
        ttsLocale: String,
        saveMedia: (filename: String, data: ByteArray) -> String,
    ): NoteAudio
}

/**
 * The one implementation of the Anki backend over a [transport]: every decision (which deck and
 * fields a duplicate check searches, which tag guards deletion, how a card is built, which note
 * types to create) is here, and the transport only reads and writes. Matches `anki_engine.AnkiEngine`.
 *
 * The transport blocks, so call the engine from `Dispatchers.IO` (`withContext` at the route). The
 * [settings] provider is read on each call, so a saved change applies at once. Thread-safe: the
 * parts with state ([NoteTypeSync], [WordCache]) guard it themselves.
 */
class AnkiEngine(
    private val transport: AnkiTransport,
    noteTypes: NoteTypeCatalog,
    private val languages: LanguageResolver,
    wordCacheStore: WordCacheStore,
    wordCacheLimits: WordCacheLimits,
    private val lemmas: CachedLemmas,
    private val settings: suspend () -> Settings,
    clock: Clock = Clock.System,
    private val audio: AudioClips? = null,
) {
    private val noteTypeSync = NoteTypeSync(transport, noteTypes, languages)

    /** The duplicate set (the engine adds each word it makes a card of) and the studied set. */
    val wordCache = WordCache(
        wordCacheStore, languages, wordCacheLimits, lemmas, clock,
        fetchKnown = { deck -> knownWords(deck, recentFirst = false) },
    ) { rootDeck -> searchNotes(deckScope(rootDeck)) }

    // --- reads ---

    fun decks(): List<String> = transport.deckNames()

    fun models(): List<String> = transport.modelNames()

    fun modelFields(modelName: String): List<String> = transport.fieldNames(modelName)

    /** The notes matching an Anki search, in Anki's order. */
    fun searchNotes(query: String): List<NoteInfo> =
        transport.findNotes(query).takeIf { it.isNotEmpty() }?.let(transport::notesInfo).orEmpty()

    fun note(noteId: Long): NoteInfo? = transport.notesInfo(listOf(noteId)).firstOrNull()

    /**
     * The first note whose headword field is [word], in any deck of [deck]'s language (the
     * top-level deck of every deck mapped to it).
     *
     * When no headword equals [word], an inflected form still counts: the note of its cached
     * dictionary form, or of the studied word it is an inflectional suffix away from (`বইগুলো` for
     * `বই`). A derived word is a different word and never matches. Free: nothing here calls AI.
     *
     * With Anki unreachable, falls back to the word cache and returns a stub note (id 0), so
     * duplicate detection still works offline. Matches `anki_engine.search_word`.
     */
    suspend fun searchWord(word: String, deck: String): NoteInfo? {
        val languageSettings = settings().languageSettings
        val roots = languageSettings.languageRootDecks(deck)
        return try {
            searchNotes(wordSearchQuery(word, roots)).firstOrNull() ?: inflectedNote(word, deck, languageSettings, roots)
        } catch (_: AnkiUnavailable) {
            val (candidates, deckWords) = inflectionCandidates(word, deck, languageSettings)
            NoteInfo(noteId = 0, modelName = "", tags = emptyList(), fields = emptyMap())
                .takeIf { (candidates + word).any { normalizeWord(it) in deckWords } }
        }
    }

    /** The note of the best of [word]'s inflection candidates that has one (the cached lemma before the stem). */
    private suspend fun inflectedNote(word: String, deck: String, languageSettings: LanguageSettings, roots: List<String>): NoteInfo? {
        val candidates = inflectionCandidates(word, deck, languageSettings).headwords.ifEmpty { return null }
        val rank = candidates.withIndex().associate { (index, candidate) -> normalizeWord(candidate) to index }
        return searchNotes(wordsSearchQuery(candidates, roots))
            .minByOrNull { note -> rank[normalizeWord(note.headword(roots).orEmpty())] ?: rank.size }
    }

    /**
     * What [word] may be an inflected form of: the headwords (its cached lemma, then the studied
     * stem under an inflectional suffix), and the language's whole-deck word set (normalized). Never
     * the derivational direction: `সতর্কতা` is its own word.
     */
    private suspend fun inflectionCandidates(word: String, deck: String, languageSettings: LanguageSettings): InflectionCandidates {
        val language = languages.forDeck(deck, languageSettings)
        val matcher = Matcher(wordCache.cachedWords(deck, languageSettings), usableSuffixes(language.knownSuffixes))
        val lemma = lemmas.lemma(language.code, word)?.takeIf { normalizeWord(it) != normalizeWord(word) }
        val stem = (matcher.match(word) as? KnownMatch.Suffixed)?.word
        return InflectionCandidates(listOfNotNull(lemma, stem).distinct(), matcher.studied)
    }

    private data class InflectionCandidates(val headwords: List<String>, val deckWords: Set<String>)

    /**
     * The headwords of [deck]'s language whose cards have left the new queue (every deck mapped to
     * the language, with subdecks), recently reviewed first when [recentFirst], plus the words only
     * seen in sentences. Free. Matches `anki_engine.known_words`.
     */
    suspend fun knownWords(deck: String, recentFirst: Boolean = true): KnownWords {
        val languageSettings = settings().languageSettings
        val roots = languageSettings.languageRootDecks(deck)
        val recent = if (recentFirst) transport.findNotes(knownQuery(roots, recentOnly = true)) else emptyList()
        val ids = (recent + transport.findNotes(knownQuery(roots))).distinct()
        if (ids.isEmpty()) return KnownWords(emptyList(), emptyList())
        val skipAscii = !languages.forDeck(deck, languageSettings).isLatinScript
        return knownVocabulary(transport.notesInfo(ids), roots, skipAscii)
    }

    /**
     * Whether the collection is reachable. When it is, refreshes the chat deck's word cache: free
     * only, since this is the status poll and must never start paid work.
     */
    suspend fun status(): AnkiStatus {
        val connected = try {
            transport.isConnected()
        } catch (_: AnkiUnavailable) {
            false
        }
        if (connected) refreshChatDeckWords()
        return AnkiStatus(connected)
    }

    private suspend fun refreshChatDeckWords() {
        val languageSettings = settings().languageSettings
        val chatDeck = languageSettings.chatDeck().ifEmpty { return }
        try {
            wordCache.refresh(chatDeck, languageSettings)
        } catch (_: AnkiUnavailable) {
            // The collection went away between the two calls; a failed refresh is not stamped, so the next poll retries.
        }
    }

    // --- writes ---

    /**
     * Adds a note for [content] to [deck]: resolves the deck's language, creates its note type on
     * first use, builds the fields, and adds audio when the settings have TTS on and the language
     * has a provider. [tags] default to the auto-generated tag. [vocabTemplates] default to the settings'. Throws
     * [IllegalArgumentException] for a cloze whose example marks no word. Matches
     * `anki_engine.create_card`.
     */
    suspend fun createCard(
        deck: String,
        type: CardType,
        content: NoteContent,
        vocabTemplates: VocabTemplates? = null,
        distractors: List<Distractor> = emptyList(),
        tags: List<String> = emptyList(),
    ): CreatedCard {
        val current = settings()
        val language = languages.forDeck(deck, current.languageSettings)
        val ttsLocale = current.languageSettings.ttsLocale(language)
        val templates = vocabTemplates ?: current.vocabCardTemplates.let { VocabTemplates(it.recognition, it.production, it.listening) }
        // Before the note type is ensured, so a refused card leaves the collection untouched.
        var fields = content.cardFields(type, templates, distractors)
        val modelName = noteTypeSync.ensure(language, current.noteTypePrefix, ttsLocale, listOf(type)).getValue(type)
        if (audio != null && current.ttsEnabled) {
            val noteAudio = audio.forNote(current, language, ttsLocale, transport::storeMedia)
            fields = embedAudioFields(fields, type, content.word, content.example, noteAudio::clip)
        }
        val noteId = transport.addNote(deck, modelName, fields, tags.ifEmpty { listOf(AUTO_GENERATED_TAG) })
        if (content.word.isNotEmpty()) wordCache.addWord(content.word, deck)
        return CreatedCard(noteId, modelName)
    }

    fun sync() = transport.sync()

    // --- note types ---

    /** Note types of [deck]'s language for [types] that exist but lack fields; changes nothing. */
    suspend fun pendingMigrations(deck: String, types: List<CardType> = CardType.entries): List<PendingMigration> {
        val current = settings()
        val language = languages.forDeck(deck, current.languageSettings)
        return noteTypeSync.pendingMigrations(language, current.noteTypePrefix, current.languageSettings.ttsLocale(language), types)
    }

    /** The app's note types in the collection that are out of date; changes nothing. */
    suspend fun templateIssues(): List<NoteTypeIssue> {
        val current = settings()
        return noteTypeSync.templateIssues(current.languageSettings, current.noteTypePrefix)
    }

    /** Rewrites [modelName]'s templates and CSS after the user approved the update. */
    suspend fun updateTemplates(
        modelName: String,
        overrides: Map<String, TemplateOverride> = emptyMap(),
        cssOverride: String? = null,
    ): TemplateUpdate {
        val current = settings()
        return noteTypeSync.updateTemplates(modelName, current.noteTypePrefix, current.languageSettings, overrides, cssOverride)
    }
}
