package com.ianhuntisaak.defs.core.ai

import kotlin.test.Test
import kotlin.test.assertEquals

class TemplateMergeTest {
    @Test
    fun oneFenceAroundTheWholeReplyIsRemovedWithItsHtmlTag() {
        assertEquals("<b>x</b>", stripCodeFence("```html\n<b>x</b>\n```"))
        assertEquals("<b>x</b>", stripCodeFence("  ```\n<b>x</b>\n```\n"))
    }

    @Test
    fun aReplyWithoutAWrappingFenceIsOnlyTrimmed() {
        assertEquals("a ``` b", stripCodeFence(" a ``` b "))
        assertEquals("", stripCodeFence("```"))
    }
}
