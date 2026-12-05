package com.ianhuntisaak.defs.core.pdf

import com.ianhuntisaak.defs.core.ai.providers.CompletionReply
import com.ianhuntisaak.defs.core.cost.AiCircuitTripped
import com.ianhuntisaak.defs.core.cost.ScriptedProvider
import com.ianhuntisaak.defs.core.cost.padded
import com.ianhuntisaak.defs.core.server.ServerEvent
import com.ianhuntisaak.defs.core.server.testBackend
import com.ianhuntisaak.defs.core.settings.SettingsPatch
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.runBlocking
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertIs

class PdfExtractionTest {
    /** Every paid call of a multi-batch extract, the JSON repairs included, is covered by the job's work plan. */
    @Test
    fun everyCallOfABatchedExtractCarriesTheWorkPlan() {
        var calls = 0
        // Malformed on each batch's own call, valid on its repair.
        val provider = ScriptedProvider { CompletionReply(if (++calls % 2 == 1) "not json" else "[]", ScriptedProvider.PRICED) }
        val backend = testBackend(provider = provider)
        runBlocking { backend.settings.save(SettingsPatch(openRouterApiKey = "sk-or-test")) }
        val batchLines = backend.shared.limits.pdf.batchLines
        val glossary = (0..batchLines).joinToString("\n") { "w$it - d$it" }
        val job = ExtractJob("passage", "passage text", glossary, emptyList(), deck = null, plannedCalls = 3) // padded to 4: room for both repairs

        val events = runBlocking { PdfExtraction(backend).events(job).toList() }

        assertEquals(4, provider.requests.size)
        assertEquals(4, backend.circuit.status().plan.used)
        assertIs<ServerEvent.Done>(events.last())
    }

    /** A job whose every batch needs a repair stops at its declared calls: the plan is a ceiling. */
    @Test
    fun aJobWhoseRepliesAllNeedARepairStopsAtItsDeclaredCalls() {
        var calls = 0
        // Malformed on each batch's own call, valid on its repair.
        val provider = ScriptedProvider { CompletionReply(if (++calls % 2 == 1) "not json" else "[]", ScriptedProvider.PRICED) }
        val backend = testBackend(provider = provider)
        runBlocking { backend.settings.save(SettingsPatch(openRouterApiKey = "sk-or-test")) }
        val batchLines = backend.shared.limits.pdf.batchLines
        val glossary = (0 until batchLines * 4).joinToString("\n") { "w$it - d$it" }
        val job = ExtractJob("passage", "passage text", glossary, emptyList(), deck = null, plannedCalls = 4)
        assertEquals(5, padded(4)) // four batches with a repair each would need 8

        assertFailsWith<AiCircuitTripped.PlanExhausted> { runBlocking { PdfExtraction(backend).events(job).toList() } }

        assertEquals(5, provider.requests.size)
        assertEquals(false, backend.circuit.status().open)
    }
}
