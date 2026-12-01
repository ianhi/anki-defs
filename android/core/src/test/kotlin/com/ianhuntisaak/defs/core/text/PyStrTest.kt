package com.ianhuntisaak.defs.core.text

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

/** Where Kotlin's own String functions differ from Python's; the table must give Python's answer. */
class PyStrTest {
    @Test
    fun casefoldDiffersFromLowercase() {
        assertEquals("strasse", PyStr.casefold("STRAẞE")) // capital sharp s
        assertEquals("οδοσ", PyStr.casefold("ΟΔΟΣ")) // no final-sigma rule
        assertEquals("fi", PyStr.casefold("ﬁ")) // ligature expands
        assertEquals("ı", PyStr.casefold("ı")) // dotless i stays (uppercase+lowercase would give "i")
        assertEquals("i̇", PyStr.casefold("İ")) // i + combining dot above
        assertEquals("s", PyStr.casefold("ſ")) // long s
        assertEquals("𐐨", PyStr.casefold("𐐀")) // Deseret, outside the BMP
        assertEquals("বাড়ি", PyStr.casefold("বাড়ি")) // no case: unchanged
    }

    @Test
    fun stripUsesPythonWhitespace() {
        assertEquals("a b", PyStr.strip("\u0085 　\u001c a b\t "))
        assertEquals("​a", PyStr.strip("​a")) // zero-width space is not whitespace
        assertTrue(PyStr.isSpace(0x85))
        assertFalse(PyStr.isSpace(0x180E))
        assertEquals("", PyStr.strip("  "))
    }
}
