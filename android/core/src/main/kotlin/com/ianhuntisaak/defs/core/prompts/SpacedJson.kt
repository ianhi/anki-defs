package com.ianhuntisaak.defs.core.prompts

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/**
 * Pretty-prints with a two-space indent, `": "` after keys, non-ASCII left as is and only quote,
 * backslash and the C0 controls escaped (kotlinx's printer also escapes DEL). Numbers keep the text
 * they were parsed from. Matches `json.dumps(value, ensure_ascii=False, indent=2)`.
 */
internal fun JsonElement.toIndentedJson(): String = buildString { appendJson(this@toIndentedJson, depth = 0, indented = true) }

/**
 * Writes on one line with `", "` between items and `": "` after keys (the spec's size limits
 * measure this text, in code points). Escapes as [toIndentedJson]. Matches
 * `json.dumps(value, ensure_ascii=False)`.
 */
internal fun JsonElement.toSpacedJson(): String = buildString { appendJson(this@toSpacedJson, depth = 0, indented = false) }

private const val INDENT = "  "

private fun StringBuilder.appendJson(element: JsonElement, depth: Int, indented: Boolean) {
    when (element) {
        is JsonPrimitive -> if (element.isString) appendQuoted(element.content) else append(element.content)
        is JsonArray -> appendContainer('[', ']', element, depth, indented) { appendJson(it, depth + 1, indented) }
        is JsonObject -> appendContainer('{', '}', element.entries, depth, indented) { (key, value) ->
            appendQuoted(key)
            append(": ")
            appendJson(value, depth + 1, indented)
        }
    }
}

private fun <T> StringBuilder.appendContainer(
    open: Char,
    close: Char,
    items: Collection<T>,
    depth: Int,
    indented: Boolean,
    appendItem: (T) -> Unit,
) {
    append(open)
    if (items.isNotEmpty()) {
        items.forEachIndexed { index, item ->
            if (indented) {
                append(if (index == 0) "\n" else ",\n")
                repeat(depth + 1) { append(INDENT) }
            } else if (index > 0) {
                append(", ")
            }
            appendItem(item)
        }
        if (indented) {
            append('\n')
            repeat(depth) { append(INDENT) }
        }
    }
    append(close)
}

private fun StringBuilder.appendQuoted(text: String) {
    append('"')
    for (c in text) {
        when (c) {
            '"' -> append("\\\"")
            '\\' -> append("\\\\")
            '\n' -> append("\\n")
            '\r' -> append("\\r")
            '\t' -> append("\\t")
            '\b' -> append("\\b")
            '\u000c' -> append("\\f")
            in '\u0000'..'\u001f' -> append("\\u%04x".format(c.code))
            else -> append(c)
        }
    }
    append('"')
}
