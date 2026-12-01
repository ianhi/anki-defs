package com.ianhuntisaak.defs

import android.content.ActivityNotFoundException
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.database.Cursor
import android.database.sqlite.SQLiteException
import android.net.Uri
import androidx.core.content.FileProvider
import com.ianhuntisaak.defs.core.anki.AnkiTransport
import com.ianhuntisaak.defs.core.anki.AnkiUnavailable
import com.ianhuntisaak.defs.core.anki.CardTemplate
import com.ianhuntisaak.defs.core.anki.ModelSnapshot
import com.ianhuntisaak.defs.core.anki.NoteField
import com.ianhuntisaak.defs.core.anki.NoteInfo
import java.io.File
import java.io.IOException
import java.util.UUID

/**
 * [AnkiTransport] over AnkiDroid's ContentProvider. Reads and writes only: no decisions and no
 * search syntax (the engine and `Headwords.kt` own those). Every failure to reach the
 * collection becomes [AnkiUnavailable].
 */
class AnkiDroidTransport(context: Context) : AnkiTransport {
    private val context = context.applicationContext
    private val resolver = this.context.contentResolver

    private fun isInstalled(): Boolean =
        context.packageManager.resolveContentProvider(AnkiDroidContract.AUTHORITY, 0) != null

    private fun hasPermission(): Boolean =
        context.checkSelfPermission(AnkiDroidContract.READ_WRITE_PERMISSION) == PackageManager.PERMISSION_GRANTED

    /** Runs a provider call, mapping the ways it fails when AnkiDroid is unreachable. */
    private fun <T> provider(what: String, block: () -> T): T {
        if (!isInstalled()) throw AnkiUnavailable("AnkiDroid is not installed")
        if (!hasPermission()) throw AnkiUnavailable("Defs has no permission to use AnkiDroid")
        return try {
            block()
        } catch (e: SecurityException) {
            throw AnkiUnavailable("AnkiDroid refused $what: ${e.message}", e)
        } catch (e: IllegalArgumentException) {
            throw AnkiUnavailable("AnkiDroid could not $what: ${e.message}", e)
        } catch (e: SQLiteException) {
            throw AnkiUnavailable("AnkiDroid's collection failed to $what: ${e.message}", e)
        }
    }

    private fun Cursor?.orUnavailable(what: String): Cursor =
        this ?: throw AnkiUnavailable("AnkiDroid returned nothing for $what")

    override fun deckNames(): List<String> = provider("list decks") {
        resolver.query(AnkiDroidContract.Deck.CONTENT_URI, arrayOf(AnkiDroidContract.Deck.DECK_NAME), null, null, null)
            .orUnavailable("list decks")
            .use { c ->
                val name = c.getColumnIndexOrThrow(AnkiDroidContract.Deck.DECK_NAME)
                buildList { while (c.moveToNext()) add(c.getString(name)) }
            }
    }

    /** Installed, permitted, and the collection answers a deck query. */
    override fun isConnected(): Boolean = try {
        deckNames()
        true
    } catch (_: AnkiUnavailable) {
        false
    }

    override fun findNotes(query: String): List<Long> = provider("search notes") {
        resolver.query(AnkiDroidContract.Note.CONTENT_URI, arrayOf(AnkiDroidContract.Note.ID), query, null, null)
            // AnkiDroid answers a search with no matches by returning no cursor.
            ?.use { c ->
                val id = c.getColumnIndexOrThrow(AnkiDroidContract.Note.ID)
                buildList { while (c.moveToNext()) add(c.getLong(id)) }
            }
            .orEmpty()
    }

    override fun notesInfo(noteIds: List<Long>): List<NoteInfo> {
        if (noteIds.isEmpty()) return emptyList()
        val models = models().associateBy { it.id }
        val byId = noteIds.chunked(NOTES_CHUNK).flatMap { readNotes(it, models) }.associateBy { it.noteId }
        return noteIds.mapNotNull(byId::get)
    }

    private fun readNotes(noteIds: List<Long>, models: Map<Long, ModelRow>): List<NoteInfo> = provider("read notes") {
        val columns = with(AnkiDroidContract.Note) { arrayOf(ID, MID, FLDS, TAGS) }
        val selection = "id in (${noteIds.joinToString(",")})"
        resolver.query(AnkiDroidContract.Note.CONTENT_URI_V2, columns, selection, null, null)
            ?.use { c ->
                val id = c.getColumnIndexOrThrow(AnkiDroidContract.Note.ID)
                val mid = c.getColumnIndexOrThrow(AnkiDroidContract.Note.MID)
                val flds = c.getColumnIndexOrThrow(AnkiDroidContract.Note.FLDS)
                val tags = c.getColumnIndexOrThrow(AnkiDroidContract.Note.TAGS)
                buildList {
                    while (c.moveToNext()) {
                        // Without its note type there are no field names to label the values.
                        val model = models[c.getLong(mid)] ?: continue
                        val values = c.getString(flds).split(AnkiDroidContract.FIELD_SEPARATOR)
                        add(
                            NoteInfo(
                                noteId = c.getLong(id),
                                modelName = model.name,
                                tags = c.getString(tags).split(' ').filter(String::isNotEmpty),
                                fields = model.fieldNames.zip(values).withIndex()
                                    .associate { (order, pair) -> pair.first to NoteField(pair.second, order) },
                            ),
                        )
                    }
                }
            }
            .orEmpty()
    }

    /** A note type as the `models` URI lists it. */
    private class ModelRow(val id: Long, val name: String, val fieldNames: List<String>, val css: String)

    private fun models(): List<ModelRow> = provider("list note types") {
        val columns = with(AnkiDroidContract.Model) { arrayOf(ID, NAME, FIELD_NAMES, CSS) }
        resolver.query(AnkiDroidContract.Model.CONTENT_URI, columns, null, null, null)
            .orUnavailable("list note types")
            .use { c ->
                val id = c.getColumnIndexOrThrow(AnkiDroidContract.Model.ID)
                val name = c.getColumnIndexOrThrow(AnkiDroidContract.Model.NAME)
                val fields = c.getColumnIndexOrThrow(AnkiDroidContract.Model.FIELD_NAMES)
                val css = c.getColumnIndexOrThrow(AnkiDroidContract.Model.CSS)
                buildList {
                    while (c.moveToNext()) {
                        val names = c.getString(fields).split(AnkiDroidContract.FIELD_SEPARATOR)
                        add(ModelRow(c.getLong(id), c.getString(name), names, c.getString(css).orEmpty()))
                    }
                }
            }
    }

    private fun model(modelName: String): ModelRow =
        models().firstOrNull { it.name == modelName }
            ?: throw AnkiUnavailable("AnkiDroid has no note type \"$modelName\"")

    override fun modelNames(): List<String> = models().map(ModelRow::name)

    override fun fieldNames(modelName: String): List<String> = model(modelName).fieldNames

    override fun readModel(modelName: String): ModelSnapshot {
        val model = model(modelName)
        val templates = provider("read templates") {
            val columns = with(AnkiDroidContract.Template) { arrayOf(NAME, QUESTION_FORMAT, ANSWER_FORMAT) }
            val order = "${AnkiDroidContract.Template.ORDINAL} asc"
            resolver.query(AnkiDroidContract.Model.templatesUri(model.id), columns, null, null, order)
                .orUnavailable("read templates")
                .use { c ->
                    val name = c.getColumnIndexOrThrow(AnkiDroidContract.Template.NAME)
                    val front = c.getColumnIndexOrThrow(AnkiDroidContract.Template.QUESTION_FORMAT)
                    val back = c.getColumnIndexOrThrow(AnkiDroidContract.Template.ANSWER_FORMAT)
                    buildMap {
                        while (c.moveToNext()) put(c.getString(name), CardTemplate(c.getString(front), c.getString(back)))
                    }
                }
        }
        return ModelSnapshot(templates, model.css)
    }
    override fun addNote(deck: String, modelName: String, fields: Map<String, String>, tags: List<String>): Long {
        val model = model(modelName)
        val deckId = deckId(deck)
        val values = ContentValues().apply {
            put(AnkiDroidContract.Note.MID, model.id)
            put(AnkiDroidContract.Note.FLDS, model.fieldNames.joinToString(AnkiDroidContract.FIELD_SEPARATOR.toString()) { fields[it].orEmpty() })
            put(AnkiDroidContract.Note.TAGS, tags.joinToString(" "))
        }
        return provider("add a note") {
            val noteId = resolver.insert(AnkiDroidContract.Note.CONTENT_URI, values)?.lastPathSegment?.toLongOrNull()
                ?: throw AnkiUnavailable("AnkiDroid did not add the note. The first field of \"$modelName\" may be empty.")
            moveCards(noteId, deckId)
            noteId
        }
    }

    /** New notes land in the current deck; this puts each of the note's cards in [deckId]. */
    private fun moveCards(noteId: Long, deckId: Long) {
        val ordinals = resolver.query(AnkiDroidContract.Card.uri(noteId), arrayOf(AnkiDroidContract.Card.ORDINAL), null, null, null)
            .orUnavailable("read the new cards")
            .use { c ->
                val ord = c.getColumnIndexOrThrow(AnkiDroidContract.Card.ORDINAL)
                buildList { while (c.moveToNext()) add(c.getInt(ord)) }
            }
        val values = ContentValues().apply { put(AnkiDroidContract.Card.DECK_ID, deckId) }
        for (ordinal in ordinals) resolver.update(AnkiDroidContract.Card.uri(noteId, ordinal), values, null, null)
    }

    private fun deckId(deck: String): Long = provider("list decks") {
        val columns = with(AnkiDroidContract.Deck) { arrayOf(DECK_ID, DECK_NAME) }
        resolver.query(AnkiDroidContract.Deck.CONTENT_URI, columns, null, null, null)
            .orUnavailable("list decks")
            .use { c ->
                val id = c.getColumnIndexOrThrow(AnkiDroidContract.Deck.DECK_ID)
                val name = c.getColumnIndexOrThrow(AnkiDroidContract.Deck.DECK_NAME)
                var found: Long? = null
                while (found == null && c.moveToNext()) if (c.getString(name) == deck) found = c.getLong(id)
                found
            }
    } ?: throw AnkiUnavailable("AnkiDroid has no deck \"$deck\"")

    override fun deleteNotes(noteIds: List<Long>) = provider("delete notes") {
        for (noteId in noteIds) resolver.delete(AnkiDroidContract.noteUri(noteId), null, null)
        Unit
    }

    /**
     * AnkiDroid reads the bytes itself, so they go through a [FileProvider] URI it may read. A
     * name other than [filename] back means the `[sound:...]` reference the engine already built
     * would point at nothing, so that is a failure. (AnkiDroid 2.25.3 appends `_<random>` to
     * every name it stores, so today this always fails; see `android/DOCS/emulator.md`.)
     */
    override fun storeMedia(filename: String, data: ByteArray) {
        val dir = File(context.cacheDir, MEDIA_OUT).resolve(UUID.randomUUID().toString())
        try {
            val file = dir.resolve(filename)
            dir.mkdirs()
            file.writeBytes(data)
            val uri = FileProvider.getUriForFile(context, "${context.packageName}.mediafiles", file)
            context.grantUriPermission(AnkiDroidContract.PACKAGE, uri, Intent.FLAG_GRANT_READ_URI_PERMISSION)
            try {
                val values = ContentValues().apply {
                    put(AnkiDroidContract.Media.FILE_URI, uri.toString())
                    put(AnkiDroidContract.Media.PREFERRED_NAME, filename.substringBeforeLast('.'))
                }
                val stored = provider("store $filename") { resolver.insert(AnkiDroidContract.Media.CONTENT_URI, values) }
                    ?: throw AnkiUnavailable("AnkiDroid did not store $filename")
                val storedName = Uri.decode(stored.lastPathSegment.orEmpty())
                if (storedName != filename) throw AnkiUnavailable("AnkiDroid stored $filename as $storedName")
            } finally {
                context.revokeUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
        } catch (e: IOException) {
            throw AnkiUnavailable("Could not stage $filename for AnkiDroid: ${e.message}", e)
        } finally {
            dir.deleteRecursively()
        }
    }

    /** Inserts the note type with one placeholder card per template, then writes each template's text. */
    override fun createModel(modelName: String, fields: List<String>, css: String, isCloze: Boolean, templates: Map<String, CardTemplate>) {
        val values = ContentValues().apply {
            put(AnkiDroidContract.Model.NAME, modelName)
            put(AnkiDroidContract.Model.FIELD_NAMES, fields.joinToString(AnkiDroidContract.FIELD_SEPARATOR.toString()))
            put(AnkiDroidContract.Model.NUM_CARDS, templates.size)
            put(AnkiDroidContract.Model.CSS, css)
            put(AnkiDroidContract.Model.TYPE, if (isCloze) AnkiDroidContract.Model.TYPE_CLOZE else 0)
        }
        provider("create note type $modelName") {
            val modelId = resolver.insert(AnkiDroidContract.Model.CONTENT_URI, values)?.lastPathSegment?.toLongOrNull()
                ?: throw AnkiUnavailable("AnkiDroid did not create note type \"$modelName\"")
            writeTemplates(modelId, templates)
        }
    }

    /** The fields URI takes one insert per field and appends it after the existing ones. */
    override fun addFields(modelName: String, fields: List<String>) {
        val modelId = model(modelName).id
        provider("add fields to $modelName") {
            for (name in fields) {
                val values = ContentValues().apply { put(AnkiDroidContract.Field.NAME, name) }
                resolver.insert(AnkiDroidContract.Model.fieldsUri(modelId), values)
                    ?: throw AnkiUnavailable("AnkiDroid did not add field \"$name\" to \"$modelName\"")
            }
        }
    }

    override fun writeTemplatesAndCss(modelName: String, templates: Map<String, CardTemplate>, css: String) {
        val model = model(modelName)
        val values = ContentValues().apply { put(AnkiDroidContract.Model.CSS, css) }
        provider("update $modelName") {
            writeTemplates(model.id, templates)
            resolver.update(AnkiDroidContract.Model.uri(model.id), values, null, null)
        }
    }

    /** Writes [templates] over the model's cards by position, so the first entry is card 1. */
    private fun writeTemplates(modelId: Long, templates: Map<String, CardTemplate>) {
        templates.entries.forEachIndexed { ordinal, (name, template) ->
            val values = ContentValues().apply {
                put(AnkiDroidContract.Template.NAME, name)
                put(AnkiDroidContract.Template.QUESTION_FORMAT, template.front)
                put(AnkiDroidContract.Template.ANSWER_FORMAT, template.back)
            }
            resolver.update(AnkiDroidContract.Model.templateUri(modelId, ordinal), values, null, null)
        }
    }

    /** Opens AnkiDroid's sync screen; the sync itself runs in AnkiDroid, so this returns at once. */
    override fun sync() {
        val intent = Intent(AnkiDroidContract.ACTION_DO_SYNC)
            .setPackage(AnkiDroidContract.PACKAGE)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        try {
            context.startActivity(intent)
        } catch (e: ActivityNotFoundException) {
            throw AnkiUnavailable("AnkiDroid is not installed or cannot sync", e)
        }
    }

    private companion object {
        /** Ids per `id in (...)` read, well under SQLite's statement limits. */
        const val NOTES_CHUNK = 500

        /** Cache subdirectory the FileProvider exposes (`res/xml/file_paths.xml`). */
        const val MEDIA_OUT = "media-out"
    }
}
