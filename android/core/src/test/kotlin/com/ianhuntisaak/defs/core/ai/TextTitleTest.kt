package com.ianhuntisaak.defs.core.ai

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull

class TextTitleTest {
    @Test
    fun quotesAndEmphasisAreStrippedFromBothEnds() {
        assertEquals("আমার বাড়ি", cleanTitle("  «আমার বাড়ি»\n", 60))
        assertEquals("A \"b\" c", cleanTitle("**\"A \"b\" c\"**", 60))
    }

    @Test
    fun theTitleIsCutAtTheLimitInCodePointsAndTrimmedAgain() {
        assertEquals("😀".repeat(3), cleanTitle("😀".repeat(5), 3))
        assertEquals("ab", cleanTitle("ab cd", 3))
    }

    @Test
    fun anEmptyReplyIsNoTitle() {
        assertNull(cleanTitle("\"**\"", 60))
        assertNull(cleanTitle("  \n", 60))
    }
}
