package com.ianhuntisaak.defs.core.text

import kotlin.test.Test
import kotlin.test.assertEquals

class RegexClassesTest {
    /** The regex class must agree with `str.isspace()` on every code point, or a pattern drifts from the spec. */
    @Test
    fun `SPACE_CLASS matches exactly the code points isSpaceCodePoint accepts`() {
        val space = textRegex("^$SPACE_CLASS$")
        val mismatches = (0..Character.MAX_CODE_POINT)
            .filter { Character.isValidCodePoint(it) && it !in 0xD800..0xDFFF }
            .filter { space.matches(String(Character.toChars(it))) != it.isSpaceCodePoint() }
        assertEquals(emptyList(), mismatches)
    }
}
