package com.ianhuntisaak.defs.core.text

import java.util.regex.Pattern

// Patterns here must mean the same on the JVM (tests) and on Android, whose ICU regex engine
// rejects `Pattern.UNICODE_CHARACTER_CLASS` and reads `\s`, `\d`, `\w`, `\b` differently from
// the JVM. So the spec's Unicode classes are spelled out: no shorthand class in a ported pattern.

/**
 * The spec's whitespace characters (the set [isSpaceCodePoint] tests), without brackets, so
 * a negated class can list them (`[^…$SPACE_CHARS]`: nesting a bracket class inside a negation
 * means different things to the JVM and to ICU).
 */
internal const val SPACE_CHARS = """\t\n\x0B\f\r\x1C-\x1F \x85\xA0\u1680\u2000-\u200A\u2028\u2029\u202F\u205F\u3000"""

/** One whitespace character of the spec's set, spelled out. */
internal const val SPACE_CLASS = "[$SPACE_CHARS]"

/** One decimal digit of the spec: any Unicode `Nd` character. */
internal const val DIGIT_CLASS = """\p{Nd}"""

/** The end of a word, as `\b` right after a word character: the next character is not a letter, number or `_`. */
internal const val WORD_END = """(?![\p{L}\p{N}_])"""

/**
 * Compiles [pattern] so `.` and `$` know only `\n` as a line break. Write whitespace as
 * [SPACE_CLASS], digits as [DIGIT_CLASS] and an end-of-word `\b` as [WORD_END]; the
 * `regexShorthand` enforcement rule rejects shorthand classes in main sources.
 */
internal fun textRegex(pattern: String): Regex = Pattern.compile(pattern, Pattern.UNIX_LINES).toRegex()
