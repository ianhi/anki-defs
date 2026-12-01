package com.ianhuntisaak.defs.core.cost

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertTrue

class AiBreakerLimitsTest {
    @Test
    fun `the real limits file parses with ascending windows and a latched ceiling`() {
        val limits = realLimits()
        for (specs in listOf(limits.aiWindows, limits.ttsWindows)) {
            val windows = specs.map(WindowSpec::toWindow)
            assertEquals(windows.sortedBy { it.span }, windows)
            assertEquals(Cooldown.UntilReset, windows.last().cooldown)
        }
        assertTrue(limits.planWindow.limit < limits.aiWindows.last().limit)
    }

    @Test
    fun `a window needs a cooldown or a latch`() {
        assertFailsWith<IllegalArgumentException> { WindowSpec("w", seconds = 10, limit = 1).toWindow() }
    }
}
