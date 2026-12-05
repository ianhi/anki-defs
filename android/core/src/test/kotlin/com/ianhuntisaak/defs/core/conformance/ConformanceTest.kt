package com.ianhuntisaak.defs.core.conformance

import org.junit.jupiter.api.Assumptions
import org.junit.jupiter.api.DynamicTest
import org.junit.jupiter.api.TestFactory
import kotlin.test.Test
import kotlin.test.assertTrue
import kotlin.test.fail

/** Runs every conformance fixture against the Kotlin backend (pending functions are skipped). */
class ConformanceTest {
    private val fixtures = Fixtures.loadAll()
    private val pending = Pending.load()
    private val fixtureFunctions = fixtures.map { it.function }.toSet()

    @TestFactory
    fun cases(): List<DynamicTest> = fixtures.flatMap { fixture ->
        fixture.cases.map { case ->
            DynamicTest.dynamicTest("${fixture.file.parentFile.name}/${fixture.file.nameWithoutExtension} :: ${case.name}") {
                val fn = Registry.functions[case.function]
                Assumptions.assumeTrue(fn != null || case.function !in pending.skipped, "pending or excluded: ${case.function}")
                checkNotNull(fn) { "${case.function} is neither registered nor pending" }
                mismatch(case, Registry.run(fn, case.input))?.let { fail("${fixture.file.name} / ${case.name}: $it") }
            }
        }
    }

    @Test
    fun everyFixtureFunctionIsRegisteredOrPending() {
        val unknown = fixtureFunctions - Registry.functions.keys - pending.skipped
        assertTrue(unknown.isEmpty(), "fixtures name functions neither registered nor pending: ${unknown.sorted()}")
    }

    @Test
    fun noFunctionIsBothRegisteredAndPending() {
        val both = Registry.functions.keys intersect pending.skipped
        assertTrue(both.isEmpty(), "registered and still pending (remove from conformance-pending.json): ${both.sorted()}")
    }

    @Test
    fun everyRegisteredOrPendingFunctionHasAFixture() {
        val orphans = (Registry.functions.keys + pending.skipped) - fixtureFunctions
        assertTrue(orphans.isEmpty(), "registry or pending entries without a fixture file: ${orphans.sorted()}")
    }

    @Test
    fun frozenListHasNoPending() {
        assertTrue(!pending.frozen || pending.functions.isEmpty(), "pending list is frozen: port ${pending.functions.sorted()}")
    }

    @Test
    fun reportPending() {
        if (pending.functions.isNotEmpty()) println("conformance: ${pending.functions.size} function(s) pending: ${pending.functions.sorted()}")
    }

    private fun mismatch(case: Fixtures.Case, outcome: Registry.Outcome): String? =
        when (val expected = case.expectation) {
            is Fixtures.Expectation.Value -> when (outcome) {
                is Registry.Outcome.Value ->
                    "expected ${expected.value}, got ${outcome.value}".takeUnless { expected.value.equivalentTo(outcome.value) }
                is Registry.Outcome.Error -> "expected ${expected.value}, got error ${outcome.error}"
            }
            is Fixtures.Expectation.Error -> when (outcome) {
                is Registry.Outcome.Value -> "expected error ${expected.error}, got ${outcome.value}"
                is Registry.Outcome.Error ->
                    "expected error ${expected.error}, got error ${outcome.error}".takeUnless { expected.error.equivalentTo(outcome.error) }
            }
        }
}
