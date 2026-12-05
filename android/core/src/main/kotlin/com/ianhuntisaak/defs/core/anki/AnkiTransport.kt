package com.ianhuntisaak.defs.core.anki

import kotlinx.serialization.Serializable

/**
 * The collection is unreachable (not installed, no permission, closed). The Kotlin counterpart
 * of the `RuntimeError` / `httpx.HTTPError` a Python transport raises.
 */
class AnkiUnavailable(message: String, cause: Throwable? = null) : Exception(message, cause)

/** One field of an existing note: its text and its position in the note type. */
@Serializable
data class NoteField(val value: String, val order: Int)

/** An existing note as the transport reads it (`AnkiNote` in `shared/types.ts`). */
@Serializable
data class NoteInfo(val noteId: Long, val modelName: String, val tags: List<String>, val fields: Map<String, NoteField>)

/**
 * The collection I/O a platform provides. No decisions, only reads and writes; no Anki search
 * syntax is built here (that is `Headwords.kt`'s job). Matches `anki_engine.AnkiTransport`.
 *
 * Calls block; callers run them off the request's event loop. An unreachable collection throws
 * [AnkiUnavailable].
 */
interface AnkiTransport : NoteTypeStore {
    fun deckNames(): List<String>

    /** Note ids matching an Anki search, in Anki's order. */
    fun findNotes(query: String): List<Long>

    /** The existing notes among [noteIds], in [noteIds] order; missing ids are skipped. */
    fun notesInfo(noteIds: List<Long>): List<NoteInfo>

    /** Add a note (duplicates allowed: the user already confirmed) and return its id. */
    fun addNote(deck: String, modelName: String, fields: Map<String, String>, tags: List<String>): Long

    fun deleteNotes(noteIds: List<Long>)

    /** Save a media file and return the name it was stored under (AnkiDroid renames every file). */
    fun storeMedia(filename: String, data: ByteArray): String

    fun sync()

    fun isConnected(): Boolean
}
