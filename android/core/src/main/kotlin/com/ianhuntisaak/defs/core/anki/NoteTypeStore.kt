package com.ianhuntisaak.defs.core.anki

import kotlinx.serialization.Serializable

/** One card template's two sides (`TemplateContent` in `shared/types.ts`). */
@Serializable
data class CardTemplate(val front: String, val back: String)

/** A note type's live templates, by name in Anki's order, and its CSS. Matches `note_type_sync.ModelSnapshot`. */
data class ModelSnapshot(val templates: Map<String, CardTemplate>, val css: String)

/** The note-type I/O each transport provides. Matches `note_type_sync.NoteTypeStore`. */
interface NoteTypeStore {
    fun modelNames(): List<String>

    /** Ordered field names of an existing note type. */
    fun fieldNames(modelName: String): List<String>

    fun readModel(modelName: String): ModelSnapshot

    /** [templates] are created in iteration order (the first is card 1). */
    fun createModel(modelName: String, fields: List<String>, css: String, isCloze: Boolean, templates: Map<String, CardTemplate>)

    /** Append fields to an existing note type, in order. */
    fun addFields(modelName: String, fields: List<String>)

    fun writeTemplatesAndCss(modelName: String, templates: Map<String, CardTemplate>, css: String)
}
