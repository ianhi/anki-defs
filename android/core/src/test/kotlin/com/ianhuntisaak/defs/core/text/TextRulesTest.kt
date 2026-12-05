package com.ianhuntisaak.defs.core.text

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

/** Where Kotlin's own String functions differ from the spec's text rules; the table must give the spec's answer. */
class TextRulesTest {
    @Test
    fun casefoldDiffersFromLowercase() {
        assertEquals("strasse", "STRAẞE".foldCase()) // capital sharp s
        assertEquals("οδοσ", "ΟΔΟΣ".foldCase()) // no final-sigma rule
        assertEquals("fi", "ﬁ".foldCase()) // ligature expands
        assertEquals("ı", "ı".foldCase()) // dotless i stays (uppercase+lowercase would give "i")
        assertEquals("i̇", "İ".foldCase()) // i + combining dot above
        assertEquals("s", "ſ".foldCase()) // long s
        assertEquals("𐐨", "𐐀".foldCase()) // Deseret, outside the BMP
        assertEquals("বাড়ি", "বাড়ি".foldCase()) // no case: unchanged
    }

    @Test
    fun trimSpaceUsesTheSpecWhitespace() {
        assertEquals("a b", "\u0085 　\u001c a b\t ".trimSpace())
        assertEquals("​a", "​a".trimSpace()) // zero-width space is not whitespace
        assertTrue(0x85.isSpaceCodePoint())
        assertFalse(0x180E.isSpaceCodePoint())
        assertEquals("", "  ".trimSpace())
    }
}
