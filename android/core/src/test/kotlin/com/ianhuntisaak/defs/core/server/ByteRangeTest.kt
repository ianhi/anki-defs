package com.ianhuntisaak.defs.core.server

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull

class ByteRangeTest {
    @Test
    fun aRangeIsClampedToTheFile() {
        assertEquals(ByteRange.Part(0, 99), ByteRange.parse("bytes=0-99", 1000))
        assertEquals(ByteRange.Part(900, 999), ByteRange.parse("bytes=900-5000", 1000))
        assertEquals(ByteRange.Part(100, 999), ByteRange.parse("bytes=100-", 1000))
        assertEquals(ByteRange.Part(950, 999), ByteRange.parse("bytes=-50", 1000))
        assertEquals(ByteRange.Part(0, 999), ByteRange.parse("bytes=-5000", 1000))
    }

    @Test
    fun aRangeStartingPastTheEndIsUnsatisfiable() {
        assertEquals(ByteRange.Unsatisfiable, ByteRange.parse("bytes=1000-", 1000))
        assertEquals(ByteRange.Unsatisfiable, ByteRange.parse("bytes=0-10", 0))
    }

    @Test
    fun anythingButOneByteRangeServesTheWholeFile() {
        assertNull(ByteRange.parse("bytes=0-1,5-6", 1000))
        assertNull(ByteRange.parse("items=0-1", 1000))
        assertNull(ByteRange.parse("bytes=9-3", 1000))
        assertNull(ByteRange.parse("bytes=a-b", 1000))
    }
}
