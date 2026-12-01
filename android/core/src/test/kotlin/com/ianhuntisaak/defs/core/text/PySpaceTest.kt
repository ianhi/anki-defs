package com.ianhuntisaak.defs.core.text

import kotlin.test.Test
import kotlin.test.assertEquals

class PySpaceTest {
    /** The regex class must agree with `str.isspace()` on every code point, or a pattern drifts from Python. */
    @Test
    fun `PY_SPACE matches exactly the code points PyStr calls space`() {
        val space = pyRegex("^$PY_SPACE$")
        val mismatches = (0..Character.MAX_CODE_POINT)
            .filter { Character.isValidCodePoint(it) && it !in 0xD800..0xDFFF }
            .filter { space.matches(String(Character.toChars(it))) != PyStr.isSpace(it) }
        assertEquals(emptyList(), mismatches)
    }
}
