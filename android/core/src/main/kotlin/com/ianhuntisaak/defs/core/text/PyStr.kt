package com.ianhuntisaak.defs.core.text

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/** The generated table of Python's Unicode and HTML data (resource `defs/python-unicode.json`), read once. */
internal val pythonTable: JsonObject by lazy {
    val text = checkNotNull(PyStr::class.java.getResource("/defs/python-unicode.json")) {
        "defs/python-unicode.json missing from :core resources"
    }.readText()
    Json.parseToJsonElement(text).jsonObject
}

/** Characters as Python's `len` counts them (code points, not UTF-16 units). */
fun String.pyLength(): Int = codePointCount(0, length)

/**
 * Python `str` semantics the JVM lacks or differs on, from a table generated from python-server's
 * Python (`scripts/python-unicode-table.py`, resource `defs/python-unicode.json`). Results agree
 * with Python on every device, whatever its own Unicode data.
 */
object PyStr {
    private class Table(
        val casefold: Map<Int, String>,
        val space: Set<Int>,
        /** Sorted, non-overlapping `[first, last]` code point ranges of the mark categories (`M*`). */
        val marks: List<IntRange>,
        val viramas: Set<Int>,
    )

    private val table: Table by lazy {
        val raw = pythonTable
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

    /** `str.casefold()`: full case folding, per code point (no final-sigma context). */
    fun casefold(s: String): String {
        val folds = table.casefold
        val out = StringBuilder(s.length)
        var i = 0
        while (i < s.length) {
            val cp = s.codePointAt(i)
            val folded = folds[cp]
            if (folded != null) out.append(folded) else out.appendCodePoint(cp)
            i += Character.charCount(cp)
        }
        return out.toString()
    }

    /** `str.isspace()` for one code point. */
    fun isSpace(codePoint: Int): Boolean = codePoint in table.space

    /** Whether `unicodedata.category(chr(cp))` starts with `M` (a combining mark). */
    fun isMark(codePoint: Int): Boolean {
        val marks = table.marks
        var low = 0
        var high = marks.size - 1
        while (low <= high) {
            val mid = (low + high) ushr 1
            val range = marks[mid]
            when {
                codePoint < range.first -> high = mid - 1
                codePoint > range.last -> low = mid + 1
                else -> return true
            }
        }
        return false
    }

    /** Whether `unicodedata.combining(chr(cp)) == 9`: a virama, which joins the next letter into a conjunct. */
    fun isVirama(codePoint: Int): Boolean = codePoint in table.viramas

    /** `len(text.split())`: the runs of code points that are not Python whitespace. */
    fun wordCount(text: String): Int {
        var count = 0
        var inWord = false
        var i = 0
        while (i < text.length) {
            val cp = text.codePointAt(i)
            val word = !isSpace(cp)
            if (word && !inWord) count++
            inWord = word
            i += Character.charCount(cp)
        }
        return count
    }

    /** `str.strip()` with no argument: trims every code point for which `isspace()` is true. */
    fun strip(s: String): String {
        var start = 0
        var end = s.length
        while (start < end) {
            val cp = s.codePointAt(start)
            if (!isSpace(cp)) break
            start += Character.charCount(cp)
        }
        while (end > start) {
            val cp = s.codePointBefore(end)
            if (!isSpace(cp)) break
            end -= Character.charCount(cp)
        }
        return s.substring(start, end)
    }

    /**
     * `str.splitlines()` without `keepends`: breaks at `\n`, `\r`, `\r\n`, `\v`, `\f`, the file, group
     * and record separators (U+001C to U+001E), NEL (U+0085) and the line and paragraph separators
     * (U+2028, U+2029). A terminator ends a line, so a final one adds no empty line and `""` has none.
     * Not `lines()`, which knows only `\n`, `\r` and `\r\n`.
     */
    fun splitlines(s: String): List<String> {
        val lines = mutableListOf<String>()
        var start = 0
        var i = 0
        while (i < s.length) {
            val c = s[i]
            if (c !in LINE_BREAKS) {
                i++
                continue
            }
            lines += s.substring(start, i)
            i += if (c == '\r' && s.getOrNull(i + 1) == '\n') 2 else 1
            start = i
        }
        if (start < s.length) lines += s.substring(start)
        return lines
    }

    private const val LINE_BREAKS = "\n\r\u000b\u000c\u001c\u001d\u001e\u0085\u2028\u2029"
}
