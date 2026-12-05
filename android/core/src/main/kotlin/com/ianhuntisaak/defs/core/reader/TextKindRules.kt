package com.ianhuntisaak.defs.core.reader

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/** What a [TextKind] allows (`shared/data/text-kinds.json`, `types.ts` `TextKindRules`). */
@Serializable
data class TextKindRules(
    val addPages: Boolean,
    val editPages: Boolean,
    val movePages: Boolean,
    val deletePages: Boolean,
    val retakePhotos: Boolean,
    val scanPages: Boolean,
) {
    companion object {
        /** Parses the bundled `text-kinds.json`; every kind must have its rules. */
        fun parseAll(text: String): Map<TextKind, TextKindRules> {
            val byName = Json.decodeFromString<Map<String, TextKindRules>>(text)
            return TextKind.entries.associateWith { kind ->
                requireNotNull(byName[kind.wire]) { "text-kinds.json has no rules for ${kind.wire}" }
            }
        }
    }
}
