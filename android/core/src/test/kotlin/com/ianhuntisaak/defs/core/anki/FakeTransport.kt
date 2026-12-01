package com.ianhuntisaak.defs.core.anki

import kotlinx.serialization.json.JsonObject

/**
 * An in-memory collection for tests (grows into the port of the Python test fake in M8).
 * [unavailable] makes every call fail as an unreachable collection does.
 */
class FakeTransport(
    var decks: MutableList<String> = mutableListOf("Default"),
    var unavailable: Boolean = false,
) : AnkiTransport {
    private fun check() {
        if (unavailable) throw AnkiUnavailable("AnkiDroid is not reachable")
    }

    override fun deckNames(): List<String> { check(); return decks.toList() }
    override fun isConnected(): Boolean { check(); return true }

    override fun findNotes(query: String): List<Long> = TODO("M8")
    override fun notesInfo(noteIds: List<Long>): List<JsonObject> = TODO("M8")
    override fun addNote(deck: String, modelName: String, fields: Map<String, String>, tags: List<String>): Long = TODO("M8")
    override fun deleteNotes(noteIds: List<Long>) = TODO("M8")
    override fun storeMedia(filename: String, data: ByteArray) = TODO("M8")
    override fun sync() = TODO("M8")
    override fun modelNames(): List<String> = TODO("M8")
    override fun fieldNames(modelName: String): List<String> = TODO("M8")
    override fun readModel(modelName: String): ModelSnapshot = TODO("M8")
    override fun createModel(modelName: String, fields: List<String>, css: String, isCloze: Boolean, templates: List<Map<String, String>>) = TODO("M8")
    override fun addFields(modelName: String, fields: List<String>) = TODO("M8")
    override fun writeTemplatesAndCss(modelName: String, templates: TemplateTexts, css: String) = TODO("M8")
}
