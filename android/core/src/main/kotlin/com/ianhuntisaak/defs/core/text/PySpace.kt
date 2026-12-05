package com.ianhuntisaak.defs.core.text

import java.util.regex.Pattern

// Patterns here must mean the same on the JVM (tests) and on Android, whose ICU regex engine
// rejects `Pattern.UNICODE_CHARACTER_CLASS` and reads `\s`, `\d`, `\w`, `\b` differently from
// the JVM. So Python's Unicode classes are spelled out: no shorthand class in a ported pattern.

/**
 * The characters Python's `\s` matches in a `str` pattern (`str.isspace()`), without brackets, so
 * a negated class can list them (`[^…$PY_SPACE_CHARS]`: nesting a bracket class inside a negation
 * means different things to the JVM and to ICU).
 */
internal const val PY_SPACE_CHARS = """\t\n\x0B\f\r\x1C-\x1F \x85\xA0\u1680\u2000-\u200A\u2028\u2029\u202F\u205F\u3000"""

/** One character Python's `\s` matches in a `str` pattern (`str.isspace()`), spelled out. */
internal const val PY_SPACE = "[$PY_SPACE_CHARS]"

/** One character Python's `\d` matches in a `str` pattern: any Unicode decimal digit. */
internal const val PY_DIGIT = """\p{Nd}"""

/** Python's `\b` right after a word character: the next character is not a letter, number or `_`. */
internal const val PY_WORD_END = """(?![\p{L}\p{N}_])"""

/**
 * Compiles [pattern] with Python `re` semantics for `str`: `.` and `$` know only `\n` as a line
 * break. Write whitespace as [PY_SPACE], digits as [PY_DIGIT] and an end-of-word `\b` as
 * [PY_WORD_END]; the `regexShorthand` enforcement rule rejects shorthand classes in main sources.
 */
internal fun pyRegex(pattern: String): Regex = Pattern.compile(pattern, Pattern.UNIX_LINES).toRegex()
