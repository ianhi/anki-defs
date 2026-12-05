package com.ianhuntisaak.defs.core.anki

import com.ianhuntisaak.defs.core.serialName
import com.ianhuntisaak.defs.core.text.WORD_END
import com.ianhuntisaak.defs.core.text.DIGIT_CLASS
import com.ianhuntisaak.defs.core.text.SPACE_CLASS
import com.ianhuntisaak.defs.core.text.textRegex
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import com.ianhuntisaak.defs.core.shared.SharedDataException
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.decodeFromJsonElement
import kotlinx.serialization.json.jsonObject

// Matches `services/note_types.py`: the note types the app creates in Anki, from the shared
// definitions in `note-types.json`. Card fields are in `CardFields.kt`.

/** The kinds of note the app makes. [wire] is the key in `note-types.json` and the request value. */
@Serializable
enum class CardType {
    @SerialName("vocab") Vocab,
    @SerialName("cloze") Cloze,
    @SerialName("mcCloze") McCloze,
    ;

    val wire: String get() = serialName()

    companion object {
        /** The type named [wire], or null for an unknown name. */
        fun fromWire(wire: String): CardType? = entries.firstOrNull { it.wire == wire }
    }
}

/** One card template of a note type, as `note-types.json` writes it (`{{LOCALE}}` not yet filled in). */
@Serializable
data class TemplateDefinition(val name: String, val front: String, val back: String)

/** A card type's shared definition: which fields, CSS and templates its note type has. */
@Serializable
data class NoteTypeDefinition(
    val version: Int = 0,
    val modelNameSuffix: String = "",
    val isCloze: Boolean = false,
    val fields: List<String>,
    val css: String,
    val templates: List<TemplateDefinition>,
)

/** A note type ready to create for one language. */
data class RenderedNoteType(
    val modelName: String,
    /** Template version, also written into every template as a comment. */
    val version: Int,
    val fields: List<String>,
    val css: String,
    val isCloze: Boolean,
    /** By template name, in Anki's order (the first is card 1). */
    val templates: Map<String, CardTemplate>,
)

/** All card types' definitions, read once from `note-types.json`. Immutable, so safe to share across threads. */
class NoteTypeCatalog private constructor(private val definitions: Map<CardType, NoteTypeDefinition>) {
    /** The shared definition of [type]. */
    operator fun get(type: CardType): NoteTypeDefinition = definitions.getValue(type)

    /**
     * The concrete note type of [type] for [language]: model name `<prefix>-<code><suffix>`, templates
     * versioned and with `{{LOCALE}}` filled in from [ttsLocale] (the language's speech locale, which
     * can differ from its code: `es-MX` speaks `es-US`). Matches `note_types.render_note_type`.
     */
    fun render(type: CardType, language: LanguageDefinition, prefix: String, ttsLocale: String): RenderedNoteType {
        val definition = get(type)
        val locale = ttsLocale.toAnkiLocale()
        val versionTag = "<!-- card-template:v${definition.version} — do not delete, used for auto-updating -->\n"
        return RenderedNoteType(
            modelName = "$prefix-${language.code}${definition.modelNameSuffix}",
            version = definition.version,
            fields = definition.fields,
            css = definition.css,
            isCloze = definition.isCloze,
            templates = definition.templates.associate {
                it.name to CardTemplate(
                    front = versionTag + it.front.replace(LOCALE_PLACEHOLDER, locale),
                    back = versionTag + it.back.replace(LOCALE_PLACEHOLDER, locale),
                )
            },
        )
    }

    companion object {
        private const val LOCALE_PLACEHOLDER = "{{LOCALE}}"
        private val json = Json { ignoreUnknownKeys = true }

        /** Parses the text of `note-types.json`; throws [SharedDataException] when a card type is missing or malformed. */
        fun parse(text: String): NoteTypeCatalog {
            try {
                val root = json.parseToJsonElement(text).jsonObject
                return NoteTypeCatalog(
                    CardType.entries.associateWith { type ->
                        json.decodeFromJsonElement<NoteTypeDefinition>(root[type.wire] ?: throw SharedDataException("note-types.json has no ${type.wire}"))
                    },
                )
            } catch (e: SerializationException) {
                throw SharedDataException("note-types.json is malformed: ${e.message}", e)
            }
        }
    }
}

/**
 * A BCP-47 locale in Anki's underscore form (`bn-IN` → `bn_IN`). Matches `note_types.locale_for_anki`.
 */
fun String.toAnkiLocale(): String = replace('-', '_')

private val TEMPLATE_VERSION = textRegex("""<!--$SPACE_CLASS*card-template:v($DIGIT_CLASS+)$WORD_END""")

/**
 * The version in a card template's `<!-- card-template:vN -->` comment; null for a template that
 * predates versioning. Matches `note_types.extract_template_version`.
 */
fun templateVersion(templateText: String): Int? =
    TEMPLATE_VERSION.find(templateText)?.groupValues?.get(1)?.asciiDigits()?.toIntOrNull()

/** Any Unicode decimal digits (which the spec reads as numbers) as their ASCII equivalents. */
private fun String.asciiDigits(): String = buildString {
    this@asciiDigits.codePoints().forEach { append(Character.digit(it, 10)) }
}
