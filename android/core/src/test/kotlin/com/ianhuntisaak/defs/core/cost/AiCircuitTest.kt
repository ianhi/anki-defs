package com.ianhuntisaak.defs.core.cost

import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import kotlin.time.Duration.Companion.seconds
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertIs
import kotlin.test.assertTrue

/** What the timeline fixtures cannot reach: threads, the exception's place in the type tree, plan scoping. */
class AiCircuitTest {
    private val clock = FakeClock()
    private val circuit = circuitOn(clock)
    private val limits = realLimits()
    private val shortLimit = limits.aiWindows.first().limit

    @Test
    fun `a trip is not caught by the exception families route code catches`() {
        val caughtByRoutes = listOf(RuntimeException::class, IllegalStateException::class, IllegalArgumentException::class)
        assertTrue(caughtByRoutes.none { it.java.isAssignableFrom(AiCircuitTripped::class.java) })
    }

    @Test
    fun `concurrent callers admit exactly the limit and no more`() {
        val attempts = shortLimit * 4
        val admitted = AtomicInteger()
        val tripped = AtomicInteger()
        val pool = Executors.newFixedThreadPool(8)
        val go = CountDownLatch(1)
        repeat(attempts) {
            pool.execute {
                go.await()
                try {
                    circuit.recordAndCheck(Meter.Ai)
                    admitted.incrementAndGet()
                } catch (_: AiCircuitTripped.WindowExceeded) {
                    tripped.incrementAndGet()
                }
            }
        }
        go.countDown()
        pool.shutdown()
        assertTrue(pool.awaitTermination(10, TimeUnit.SECONDS))
        assertEquals(shortLimit, admitted.get())
        assertEquals(attempts - shortLimit, tripped.get())
    }

    @Test
    fun `a plan handle never covers the TTS meter`() {
        val plan = circuit.declarePlan(10, "bulk")
        repeat(limits.ttsWindows.first().limit) { circuit.recordAndCheck(Meter.Tts, plan) }
        assertFailsWith<AiCircuitTripped.WindowExceeded> { circuit.recordAndCheck(Meter.Tts, plan) }
        assertEquals(0, circuit.status().plan.used)
    }

    @Test
    fun `workPlan releases its reservation when the job throws`() {
        val allowance = limits.planWindow.limit
        assertFailsWith<IllegalStateException> {
            circuit.workPlan(allowance, "failing job") { error("job failed") }
        }
        assertEquals(0, circuit.status().plan.reserved)
        circuit.workPlan(allowance, "next job") { assertIs<Plan>(it) }
    }

    @Test
    fun `a refused plan is reported with its notice and nothing is recorded`() {
        val refusal = assertFailsWith<AiCircuitTripped.PlanRefused> {
            circuit.declarePlan(limits.planWindow.limit + 1, "too big")
        }
        assertEquals("plan", refusal.window)
        assertEquals(refusal.notice, circuit.status().refusal)
        assertEquals(0, circuit.status().windows.sumOf { it.count })
    }
}
