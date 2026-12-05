package com.ianhuntisaak.defs.core.pdf

import com.ianhuntisaak.defs.core.text.PyStr

/** The kinds of PDF section an extract turns into cards; the client's `contentType` names them. */
enum class ExtractableType(val wire: String) {
    Vocab("vocab"),
    Glossary("glossary"),
    Passage("passage"),
    ;

    companion object {
        /** The type named [wire], or null for a section that cannot be extracted (prose, exercise, anything unknown). */
        fun fromWire(wire: String): ExtractableType? = entries.firstOrNull { it.wire == wire }
    }
}

/** The lines of [text] that hold something: Python's `splitlines()` minus those `strip()` empties. Not `lines()`/`trim()`. */
internal fun contentLines(text: String): List<String> = PyStr.splitlines(text).filter { PyStr.strip(it).isNotEmpty() }

/**
 * The AI calls an extract of [contentType] will make, from the text alone (no AI): what the
 * confirmation gate compares. Vocab and glossary: one pair-extraction call, then one card call per
 * [batchLines] pairs (a pair is estimated as one non-empty line). A passage: one call per
 * [batchLines] glossary lines, or one without a glossary. Anything else makes none. Matches
 * `pdf.planned_calls`.
 */
fun plannedCalls(contentType: String, primaryText: String, glossaryText: String, batchLines: Int): Int =
    when (ExtractableType.fromWire(contentType)) {
        ExtractableType.Passage -> maxOf(1, batches(contentLines(glossaryText).size, batchLines))
        ExtractableType.Vocab, ExtractableType.Glossary -> 1 + batches(contentLines(primaryText).size, batchLines)
        null -> 0
    }

private fun batches(lines: Int, batchLines: Int): Int = (lines + batchLines - 1) / batchLines
