package com.ianhuntisaak.defs.core.cards

import com.ianhuntisaak.defs.core.cost.Usage
import com.ianhuntisaak.defs.core.cost.Completion
import kotlinx.coroutines.test.runTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertIs

private fun reply(text: String) = Completion(text, Usage(1, 0, 1, "test", "model", 0.0))

class ModelJsonTest {
    @Test
    fun `a valid reply never asks for a repair`() = runTest {
        var repairs = 0
        val result = parseModelJsonHealing("""{"a": 1}""") { repairs++; reply("{}") }.parsed
        assertIs<ModelJson.Valid>(result)
        assertEquals(0, repairs)
    }

    @Test
    fun `a malformed reply is repaired once and the repair is parsed`() = runTest {
        val sent = mutableListOf<String>()
        val result = parseModelJsonHealing("{a: 1}") { sent += it; reply("""{"a": 1}""") }.parsed
        assertIs<ModelJson.Valid>(result)
        assertEquals(listOf("{a: 1}"), sent)
    }

    @Test
    fun `a repair that is still malformed is returned, not retried`() = runTest {
        var repairs = 0
        val result = parseModelJsonHealing("{a: 1}") { repairs++; reply("still {broken") }.parsed
        assertIs<ModelJson.Malformed>(result)
        assertEquals(1, repairs)
    }
}
