package com.ianhuntisaak.defs.core.anki

/** Template name → (front, back). Port of `note_type_sync.TemplateTexts`. */
typealias TemplateTexts = Map<String, Pair<String, String>>

/** A note type's live templates and CSS. Port of `note_type_sync.ModelSnapshot`. */
data class ModelSnapshot(val templates: TemplateTexts, val css: String)

/** The note-type I/O each transport provides. Port of `note_type_sync.NoteTypeStore`. */
interface NoteTypeStore {
    fun modelNames(): List<String>

    /** Ordered field names of an existing note type. */
    fun fieldNames(modelName: String): List<String>

    fun readModel(modelName: String): ModelSnapshot

    /** [templates] items have `Name`/`Front`/`Back` keys. */
    fun createModel(modelName: String, fields: List<String>, css: String, isCloze: Boolean, templates: List<Map<String, String>>)

    /** Append fields to an existing note type, in order. */
    fun addFields(modelName: String, fields: List<String>)

    fun writeTemplatesAndCss(modelName: String, templates: TemplateTexts, css: String)
}
