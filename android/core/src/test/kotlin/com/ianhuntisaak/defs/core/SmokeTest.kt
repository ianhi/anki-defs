package com.ianhuntisaak.defs.core

import java.io.File
import kotlin.test.Test
import kotlin.test.assertTrue

class SmokeTest {
    @Test
    fun sharedDirIsVisibleToTests() {
        val shared = File(System.getProperty("defs.sharedDir"))
        assertTrue(File(shared, "data/models.json").isFile, "shared/ not found at $shared")
    }
}
