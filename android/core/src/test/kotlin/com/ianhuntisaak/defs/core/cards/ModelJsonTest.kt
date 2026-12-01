package com.ianhuntisaak.defs.core.cards

import kotlinx.coroutines.test.runTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertIs

class ModelJsonTest {
    @Test
    fun `a valid reply never asks for a repair`() = runTest {
        var repairs = 0
        val result = parseModelJsonHealing("""{"a": 1}""") { repairs++; "{}" }
        assertIs<ModelJson.Valid>(result)
        assertEquals(0, repairs)
    }

    @Test
    fun `a malformed reply is repaired once and the repair is parsed`() = runTest {
        val sent = mutableListOf<String>()
        val result = parseModelJsonHealing("{a: 1}") { sent += it; """{"a": 1}""" }
        assertIs<ModelJson.Valid>(result)
        assertEquals(listOf("{a: 1}"), sent)
    }

    @Test
    fun `a repair that is still malformed is returned, not retried`() = runTest {
        var repairs = 0
        val result = parseModelJsonHealing("{a: 1}") { repairs++; "still {broken" }
        assertIs<ModelJson.Malformed>(result)
        assertEquals(1, repairs)
    }
}
