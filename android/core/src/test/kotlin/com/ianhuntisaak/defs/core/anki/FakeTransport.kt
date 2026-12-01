package com.ianhuntisaak.defs.core.anki

/**
 * An in-memory collection for tests (grows into the port of the Python test fake in M8).
 * [unavailable] makes every call fail as an unreachable collection does.
 */
class FakeTransport(
    val decks: MutableList<String> = mutableListOf("Default"),
    var unavailable: Boolean = false,
) : AnkiTransport {
    private fun requireReachable() {
        if (unavailable) throw AnkiUnavailable("AnkiDroid is not reachable")
    }

    override fun deckNames(): List<String> = decks.toList().also { requireReachable() }
    override fun isConnected(): Boolean = true.also { requireReachable() }

    override fun findNotes(query: String): List<Long> = TODO("M8")
    override fun notesInfo(noteIds: List<Long>): List<NoteInfo> = TODO("M8")
    override fun addNote(deck: String, modelName: String, fields: Map<String, String>, tags: List<String>): Long = TODO("M8")
    override fun deleteNotes(noteIds: List<Long>) = TODO("M8")
    override fun storeMedia(filename: String, data: ByteArray) = TODO("M8")
    override fun sync() = TODO("M8")
    override fun modelNames(): List<String> = TODO("M8")
    override fun fieldNames(modelName: String): List<String> = TODO("M8")
    override fun readModel(modelName: String): ModelSnapshot = TODO("M8")
    override fun createModel(modelName: String, fields: List<String>, css: String, isCloze: Boolean, templates: Map<String, CardTemplate>) = TODO("M8")
    override fun addFields(modelName: String, fields: List<String>) = TODO("M8")
    override fun writeTemplatesAndCss(modelName: String, templates: Map<String, CardTemplate>, css: String) = TODO("M8")
}
