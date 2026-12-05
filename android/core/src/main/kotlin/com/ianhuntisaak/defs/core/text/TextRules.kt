package com.ianhuntisaak.defs.core.text

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/**
 * The generated Unicode table (resource `defs/unicode-text.json`, written by `scripts/unicode-text-table.py`):
 * case foldings, whitespace, mark categories, viramas and HTML named references. It fixes these answers
 * on every device, whatever Unicode data its own JVM or Android release carries.
 */
internal val unicodeTable: JsonObject by lazy {
    val text = checkNotNull(UnicodeTable::class.java.getResource("/defs/unicode-text.json")) {
        "defs/unicode-text.json missing from :core resources"
    }.readText()
    Json.parseToJsonElement(text).jsonObject
}

/** The number of code points (not UTF-16 units): the length every limit and slice in the spec counts. */
fun String.codePointLength(): Int = codePointCount(0, length)

/** The typed view of [unicodeTable] the text rules below read. */
private object UnicodeTable {
    class Table(
        val casefold: Map<Int, String>,
        val space: Set<Int>,
        /** Sorted, non-overlapping `[first, last]` code point ranges of the mark categories (`M*`). */
        val marks: List<IntRange>,
        val viramas: Set<Int>,
    )

    val table: Table by lazy {
        val raw = unicodeTable
        Table(
            casefold = raw.getValue("casefold").jsonObject.entries.associate { (cp, folded) ->
                cp.toInt(16) to folded.jsonPrimitive.content
            },
            space = raw.getValue("space").jsonArray.map { it.jsonPrimitive.content.toInt(16) }.toSet(),
            marks = raw.getValue("marks").jsonArray.map {
                val (first, last) = it.jsonPrimitive.content.split('-').let { parts -> parts.first() to parts.last() }
                first.toInt(16)..last.toInt(16)
            },
            viramas = raw.getValue("viramas").jsonArray.map { it.jsonPrimitive.content.toInt(16) }.toSet(),
        )
    }
}

private const val LINE_BREAKS = "\n\r\u000b\u000c\u001c\u001d\u001e\u0085\u2028\u2029"

/** Unicode full case folding, per code point (no final-sigma context). Not `lowercase()`. */
fun String.foldCase(): String {
    val folds = UnicodeTable.table.casefold
    val out = StringBuilder(length)
    var i = 0
    while (i < length) {
        val cp = codePointAt(i)
        val folded = folds[cp]
        if (folded != null) out.append(folded) else out.appendCodePoint(cp)
        i += Character.charCount(cp)
    }
    return out.toString()
}

/** Whether this code point is whitespace in the spec's set (see "Text rules" in `shared/DOCS/conformance.md`). */
fun Int.isSpaceCodePoint(): Boolean = this in UnicodeTable.table.space

/** Whether this code point is a combining mark (Unicode general category `M*`). */
fun Int.isMarkCodePoint(): Boolean {
    val marks = UnicodeTable.table.marks
    var low = 0
    var high = marks.size - 1
    while (low <= high) {
        val mid = (low + high) ushr 1
        val range = marks[mid]
        when {
            this < range.first -> high = mid - 1
            this > range.last -> low = mid + 1
            else -> return true
        }
    }
    return false
}

/** Whether this code point is a virama (canonical combining class 9), which joins the next letter into a conjunct. */
fun Int.isViramaCodePoint(): Boolean = this in UnicodeTable.table.viramas

/** The number of runs of code points that are not whitespace. */
fun String.wordCount(): Int {
    var count = 0
    var inWord = false
    var i = 0
    while (i < length) {
        val cp = codePointAt(i)
        val word = !cp.isSpaceCodePoint()
        if (word && !inWord) count++
        inWord = word
        i += Character.charCount(cp)
    }
    return count
}

/** Trims whitespace (the spec's set, by code point) from both ends. */
fun String.trimSpace(): String {
    var start = 0
    var end = length
    while (start < end) {
        val cp = codePointAt(start)
        if (!cp.isSpaceCodePoint()) break
        start += Character.charCount(cp)
    }
    while (end > start) {
        val cp = codePointBefore(end)
        if (!cp.isSpaceCodePoint()) break
        end -= Character.charCount(cp)
    }
    return substring(start, end)
}

/**
 * Splits into lines at `\n`, `\r`, `\r\n`, `\v`, `\f`, the file, group and record separators
 * (U+001C to U+001E), NEL (U+0085) and the line and paragraph separators (U+2028, U+2029). A
 * terminator ends a line, so a final one adds no empty line and `""` has none. Not `lines()`, which
 * knows only `\n`, `\r` and `\r\n`.
 */
fun String.splitLines(): List<String> {
    val lines = mutableListOf<String>()
    var start = 0
    var i = 0
    while (i < length) {
        val c = this[i]
        if (c !in LINE_BREAKS) {
            i++
            continue
        }
        lines += substring(start, i)
        i += if (c == '\r' && getOrNull(i + 1) == '\n') 2 else 1
        start = i
    }
    if (start < length) lines += substring(start)
    return lines
}
