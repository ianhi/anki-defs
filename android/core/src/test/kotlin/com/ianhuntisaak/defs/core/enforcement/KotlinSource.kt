package com.ianhuntisaak.defs.core.enforcement

/** The contents of one string literal, the line it starts on, and whether it is a raw `"""…"""` string. */
data class StringLiteral(val line: Int, val text: String, val raw: Boolean = false)

/**
 * A Kotlin file split into what the enforcement rules look at: [code] (comments and string
 * literals blanked) and [strings] (literal contents, with their line). Blanking keeps line
 * numbers. A small lexer, enough for our own sources: line and block comments, `"…"`, `"""…"""`
 * and char literals.
 */
class KotlinSource(val path: String, text: String) {
    val code: String
    val strings: List<StringLiteral>

    init {
        val code = StringBuilder(text.length)
        val strings = mutableListOf<StringLiteral>()
        var line = 1
        var i = 0
        fun blank(c: Char) = code.append(if (c == '\n') '\n' else ' ')
        while (i < text.length) {
            val c = text[i]
            when {
                text.startsWith("//", i) -> {
                    while (i < text.length && text[i] != '\n') { blank(text[i]); i++ }
                    continue
                }
                text.startsWith("/*", i) -> {
                    val end = text.indexOf("*/", i + 2).let { if (it < 0) text.length else it + 2 }
                    while (i < end) { if (text[i] == '\n') line++; blank(text[i]); i++ }
                    continue
                }
                text.startsWith("\"\"\"", i) -> {
                    val end = text.indexOf("\"\"\"", i + 3).let { if (it < 0) text.length else it + 3 }
                    strings += StringLiteral(line, text.substring(i + 3, maxOf(i + 3, end - 3)), raw = true)
                    while (i < end) { if (text[i] == '\n') line++; blank(text[i]); i++ }
                    continue
                }
                c == '"' || c == '\'' -> {
                    val start = i
                    i++
                    while (i < text.length && text[i] != c && text[i] != '\n') i += if (text[i] == '\\') 2 else 1
                    i = minOf(i + 1, text.length)
                    if (c == '"') strings += StringLiteral(line, text.substring(start + 1, maxOf(start + 1, i - 1)))
                    repeat(i - start) { code.append(' ') }
                    continue
                }
            }
            if (c == '\n') line++
            code.append(c)
            i++
        }
        this.code = code.toString()
        this.strings = strings
    }

    /** 1-based line of [index] in [code]. */
    fun lineOf(index: Int): Int = code.substring(0, index).count { it == '\n' } + 1
}
