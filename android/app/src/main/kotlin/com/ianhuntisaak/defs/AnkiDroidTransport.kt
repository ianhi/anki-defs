package com.ianhuntisaak.defs

import android.content.Context
import android.content.pm.PackageManager
import android.database.Cursor
import android.database.sqlite.SQLiteException
import com.ianhuntisaak.defs.core.anki.AnkiTransport
import com.ianhuntisaak.defs.core.anki.AnkiUnavailable
import com.ianhuntisaak.defs.core.anki.CardTemplate
import com.ianhuntisaak.defs.core.anki.ModelSnapshot
import com.ianhuntisaak.defs.core.anki.NoteInfo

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

    override fun findNotes(query: String): List<Long> = TODO("M9a")
    override fun notesInfo(noteIds: List<Long>): List<NoteInfo> = TODO("M9a")
    override fun modelNames(): List<String> = TODO("M9a")
    override fun fieldNames(modelName: String): List<String> = TODO("M9a")
    override fun readModel(modelName: String): ModelSnapshot = TODO("M9a")
    override fun addNote(deck: String, modelName: String, fields: Map<String, String>, tags: List<String>): Long = TODO("M9b")
    override fun deleteNotes(noteIds: List<Long>) = TODO("M9b")
    override fun storeMedia(filename: String, data: ByteArray) = TODO("M9b")
    override fun createModel(modelName: String, fields: List<String>, css: String, isCloze: Boolean, templates: Map<String, CardTemplate>) = TODO("M9c")
    override fun addFields(modelName: String, fields: List<String>) = TODO("M9c")
    override fun writeTemplatesAndCss(modelName: String, templates: Map<String, CardTemplate>, css: String) = TODO("M9c")
    override fun sync() = TODO("M9c")
}
