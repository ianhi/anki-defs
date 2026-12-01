package com.ianhuntisaak.defs.core.text

import java.util.regex.Pattern

/**
 * Regex source for one character Python's `\s` matches in a `str` pattern, which is `str.isspace()`:
 * Unicode White_Space (Java's `\s` under [pyRegex]) plus the separators U+001C..U+001F.
 */
internal const val PY_SPACE = """[\s\x1c-\x1f]"""

/**
 * Compiles [pattern] with Python `re` semantics for `str`: `.` and `$` know only `\n` as a line
 * break, and `\d`, `\w` and `\b` are Unicode-aware. Write whitespace as [PY_SPACE], not `\s`.
 */
internal fun pyRegex(pattern: String): Regex =
    Pattern.compile(pattern, Pattern.UNIX_LINES or Pattern.UNICODE_CHARACTER_CLASS).toRegex()
