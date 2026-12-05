package com.ianhuntisaak.defs.core.reader

import com.ianhuntisaak.defs.core.text.isSpaceCodePoint
import com.ianhuntisaak.defs.core.text.trimSpace
import com.ianhuntisaak.defs.core.text.codePointLength

/** The title of a Text with nothing to name it. */
const val UNTITLED = "Untitled"

/** The title of a PDF Text when its file name gives nothing better. */
const val DEFAULT_PDF_TITLE = "PDF"

// An auto-title is a short heading (a first line up to this long) or the first few words.
private const val AUTO_TITLE_CHARS = 24
private const val AUTO_TITLE_WORDS = 3

// The code points [splitLines] breaks lines at.
private val LINE_BREAKS = setOf(0x0A, 0x0B, 0x0C, 0x0D, 0x1C, 0x1D, 0x1E, 0x85, 0x2028, 0x2029)

// Characters stripped from the end of a truncated title.
private val TRAILING = setOf(' '.code, ','.code, ';'.code, ':'.code, 0x0964)

/**
 * A short title from [content]: its first non-blank line when that is short (a heading), else
 * its first few words, cut to 24 code points. Matches `texts_store.auto_title`.
 */
fun autoTitle(content: String): String {
    val first = firstLine(content)
    if (first.isEmpty()) return UNTITLED
    if (first.codePointLength() <= AUTO_TITLE_CHARS) return first
    var title = ""
    for (word in first.splitWhitespace().take(AUTO_TITLE_WORDS)) {
        if (title.isNotEmpty() && title.codePointLength() + 1 + word.codePointLength() > AUTO_TITLE_CHARS) break
        title = if (title.isEmpty()) word else "$title $word"
    }
    val cut = title.codePoints().toArray().take(AUTO_TITLE_CHARS).dropLastWhile { it in TRAILING }
    return String(cut.toIntArray(), 0, cut.size) + "…"
}

/** The first line with a non-space character, stripped (the stripped text up to its first line break). */
private fun firstLine(content: String): String {
    val stripped = content.trimSpace()
    val end = stripped.codePoints().toArray().let { cps ->
        var offset = 0
        for (cp in cps) {
            if (cp in LINE_BREAKS) break
            offset += Character.charCount(cp)
        }
        offset
    }
    return (stripped.substring(0, end)).trimSpace()
}

/** Splits at runs of whitespace; no empty words. */
private fun String.splitWhitespace(): List<String> {
    val words = mutableListOf<String>()
    val current = StringBuilder()
    codePoints().forEach { cp ->
        if (cp.isSpaceCodePoint()) {
            if (current.isNotEmpty()) words += current.toString().also { current.clear() }
        } else {
            current.appendCodePoint(cp)
        }
    }
    if (current.isNotEmpty()) words += current.toString()
    return words
}
