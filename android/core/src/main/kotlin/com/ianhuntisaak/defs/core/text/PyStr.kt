package com.ianhuntisaak.defs.core.text

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/**
 * Python `str` semantics the JVM lacks or differs on, from a table generated from python-server's
 * Python (`scripts/python-unicode-table.py`, resource `defs/python-unicode.json`). Results agree
 * with Python on every device, whatever its own Unicode data.
 */
object PyStr {
    private class Table(val casefold: Map<Int, String>, val space: Set<Int>)

    private val table: Table by lazy {
        val text = checkNotNull(PyStr::class.java.getResource("/defs/python-unicode.json")) {
            "defs/python-unicode.json missing from :core resources"
        }.readText()
        val raw = Json.parseToJsonElement(text) as JsonObject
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

    /** `str.strip()` with no argument: trims every code point for which `isspace()` is true. */
    fun strip(s: String): String {
        var start = 0
        var end = s.length
        while (start < end && isSpace(s.codePointAt(start))) start += Character.charCount(s.codePointAt(start))
        while (end > start && isSpace(s.codePointBefore(end))) end -= Character.charCount(s.codePointBefore(end))
        return s.substring(start, end)
    }
}
