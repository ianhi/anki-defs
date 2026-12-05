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

/**
 * Python `str` semantics the JVM lacks or differs on, from a table generated from python-server's
 * Python (`scripts/python-unicode-table.py`, resource `defs/python-unicode.json`). Results agree
 * with Python on every device, whatever its own Unicode data.
 */
object PyStr {
    private class Table(val casefold: Map<Int, String>, val space: Set<Int>)

    private val table: Table by lazy {
        val raw = pythonTable
        Table(
            casefold = raw.getValue("casefold").jsonObject.entries.associate { (cp, folded) ->
                cp.toInt(16) to folded.jsonPrimitive.content
            },
            space = raw.getValue("space").jsonArray.map { it.jsonPrimitive.content.toInt(16) }.toSet(),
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
}
