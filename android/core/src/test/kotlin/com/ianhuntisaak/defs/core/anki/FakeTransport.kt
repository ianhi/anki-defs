package com.ianhuntisaak.defs.core.anki

import com.ianhuntisaak.defs.core.db.JvmDriverErrors
import com.ianhuntisaak.defs.core.db.Database
import com.ianhuntisaak.defs.core.db.WordCacheStore
import com.ianhuntisaak.defs.core.language.LanguageResolver
import com.ianhuntisaak.defs.core.reader.CachedLemmas
import com.ianhuntisaak.defs.core.settings.Settings
import com.ianhuntisaak.defs.core.shared.DataFile
import com.ianhuntisaak.defs.core.shared.DirectoryAssetSource
import com.ianhuntisaak.defs.core.shared.SharedFiles
import kotlinx.coroutines.runBlocking
import java.io.File
import kotlin.time.Clock

/** A note in the fake collection; [studied] is what `-is:new` selects. */
data class FakeNote(
    val id: Long,
    val deck: String,
    val model: String,
    val fields: Map<String, String>,
    val tags: List<String> = emptyList(),
    val studied: Boolean = false,
)

/** A note type in the fake collection. */
data class FakeModel(
    val fields: MutableList<String>,
    var templates: Map<String, CardTemplate> = emptyMap(),
    var css: String = "",
    val isCloze: Boolean = false,
)

/** A write to the note types, in the order it happened. */
sealed interface ModelWrite {
    data class Created(val modelName: String) : ModelWrite
    data class FieldsAdded(val modelName: String, val fields: List<String>) : ModelWrite
    data class TemplatesWritten(val modelName: String) : ModelWrite
}

/**
 * An in-memory collection for tests: the Kotlin counterpart of `tests/scenario_fakes.FakeTransport`.
 * [findNotes] understands exactly what the engine's query builders emit (quoted deck terms, quoted
 * `Field:value` terms, `-is:new`, `rated:N` ignored) and fails on anything else, so a new kind of
 * query cannot pass silently. [unavailable] makes every call fail as an unreachable collection does.
 */
class FakeTransport(
    val decks: MutableList<String> = mutableListOf("Default"),
    var unavailable: Boolean = false,
    val models: MutableMap<String, FakeModel> = mutableMapOf(),
    notes: List<FakeNote> = emptyList(),
) : AnkiTransport {
    val notes: MutableMap<Long, FakeNote> = notes.associateBy { it.id }.toMutableMap()
    val modelWrites = mutableListOf<ModelWrite>()
    val media = mutableListOf<String>()
    var syncs = 0
        private set

    private var nextId = maxOf(FIRST_NOTE_ID_AFTER, notes.maxOfOrNull { it.id } ?: 0) + 1

    private fun reachable() {
        if (unavailable) throw AnkiUnavailable("AnkiDroid is not reachable")
    }

    override fun deckNames(): List<String> = decks.toList().also { reachable() }
    override fun isConnected(): Boolean = true.also { reachable() }
    override fun sync() = reachable().also { syncs++ }
    override fun storeMedia(filename: String, data: ByteArray): String = filename.also { reachable(); media += it }

    override fun findNotes(query: String): List<Long> {
        reachable()
        val terms = QUOTED.findAll(query).map { it.groupValues[1].replace(UNESCAPE, "$1") }.toList()
        val glue = QUOTED.replace(query, " ").replace("(", " ( ").replace(")", " ) ").split(' ').filter { it.isNotEmpty() }
        val unknown = glue.filter { it !in ALLOWED_GLUE && !it.startsWith("rated:") }
        check(unknown.isEmpty()) { "FakeTransport cannot evaluate $unknown in $query" }
        val deckTerms = terms.filter { it.startsWith("deck:") }.map { it.removePrefix("deck:") }
        val fieldTerms = terms.filterNot { it.startsWith("deck:") }.map { it.substringBefore(':') to it.substringAfter(':') }
        return notes.values.filter { note ->
            (deckTerms.isEmpty() || deckTerms.any { note.isIn(it) }) &&
                (fieldTerms.isEmpty() || fieldTerms.any { (name, value) -> note.fieldIs(name, value) }) &&
                ("-is:new" !in glue || note.studied)
        }.map { it.id }
    }

    override fun notesInfo(noteIds: List<Long>): List<NoteInfo> {
        reachable()
        return noteIds.mapNotNull { id ->
            val note = notes[id] ?: return@mapNotNull null
            NoteInfo(
                noteId = id,
                modelName = note.model,
                tags = note.tags,
                fields = models.getValue(note.model).fields.withIndex()
                    .associate { (order, name) -> name to NoteField(note.fields[name].orEmpty(), order) },
            )
        }
    }

    override fun addNote(deck: String, modelName: String, fields: Map<String, String>, tags: List<String>): Long {
        reachable()
        check(deck in decks) { "deck was not found: $deck" }
        check(modelName in models) { "model was not found: $modelName" }
        return nextId++.also { notes[it] = FakeNote(it, deck, modelName, fields, tags) }
    }

    override fun modelNames(): List<String> = models.keys.toList().also { reachable() }
    override fun fieldNames(modelName: String): List<String> = models.getValue(modelName).fields.toList().also { reachable() }

    override fun readModel(modelName: String): ModelSnapshot {
        reachable()
        return models.getValue(modelName).let { ModelSnapshot(it.templates, it.css) }
    }

    override fun createModel(modelName: String, fields: List<String>, css: String, isCloze: Boolean, templates: Map<String, CardTemplate>) {
        reachable()
        modelWrites += ModelWrite.Created(modelName)
        models[modelName] = FakeModel(fields.toMutableList(), templates, css, isCloze)
    }

    override fun addFields(modelName: String, fields: List<String>) {
        reachable()
        modelWrites += ModelWrite.FieldsAdded(modelName, fields)
        models.getValue(modelName).fields += fields
    }

    override fun writeTemplatesAndCss(modelName: String, templates: Map<String, CardTemplate>, css: String) {
        reachable()
        modelWrites += ModelWrite.TemplatesWritten(modelName)
        models.getValue(modelName).let {
            it.templates = templates
            it.css = css
        }
    }

    private fun FakeNote.isIn(term: String): Boolean =
        if (term.endsWith("::*")) deck.startsWith(term.dropLast(1)) else deck == term

    private fun FakeNote.fieldIs(name: String, value: String): Boolean =
        fields[name].orEmpty().trim().lowercase() == value.trim().lowercase()

    private companion object {
        /** The first note added gets an id above this and above every seeded id. */
        const val FIRST_NOTE_ID_AFTER = 1000L
        val QUOTED = Regex(""""((?:[^"\\]|\\.)*)"""")
        val UNESCAPE = Regex("""\\(.)""")
        val ALLOWED_GLUE = setOf("OR", "(", ")", "-is:new")
    }
}

/** An engine over [transport] with the repo's shared files, default settings and an in-memory word cache. */
fun testEngine(
    transport: FakeTransport,
    settings: Settings = TestShared.defaultSettings,
    lemmas: CachedLemmas = MapLemmas(),
    clock: Clock = Clock.System,
    audio: AudioClips? = null,
): AnkiEngine = AnkiEngine(
    transport,
    NoteTypeCatalog.parse(TestShared.files.data(DataFile.NoteTypes)),
    LanguageResolver(TestShared.files.languages),
    WordCacheStore(runBlocking { Database.open(":memory:", TestShared.assets, JvmDriverErrors) }),
    TestShared.files.limits.wordCache,
    lemmas,
    { settings },
    clock,
    audio,
)

/** A lemma cache over [bySurface] (surface in [normalizeWord] form to lemma), the same for every language. */
class MapLemmas(private val bySurface: Map<String, String> = emptyMap()) : CachedLemmas {
    override suspend fun lemma(languageCode: String, surface: String): String? = bySurface[normalizeWord(surface)]

    override suspend fun lemmas(languageCode: String): Map<String, String> = bySurface
}

/** The repo's `shared/` files, loaded once for the Anki tests. */
object TestShared {
    val assets = DirectoryAssetSource(File(System.getProperty("defs.repoRoot")))
    val files: SharedFiles by lazy { SharedFiles.load(assets) }
    val defaultSettings: Settings by lazy { Settings.parseDefaults(checkNotNull(assets.read("shared/defaults/settings.json")).decodeToString()) }
}
