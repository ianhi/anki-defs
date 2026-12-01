package com.ianhuntisaak.defs.core.conformance

import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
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
                Assumptions.assumeTrue(fn != null || case.function !in pending.functions, "pending: ${case.function}")
                checkNotNull(fn) { "${case.function} is neither registered nor pending" }
                mismatch(case, run(fn, case.input))?.let { fail("${fixture.file.name} / ${case.name}: $it") }
            }
        }
    }

    @Test
    fun everyFixtureFunctionIsRegisteredOrPending() {
        val unknown = fixtureFunctions - Registry.functions.keys - pending.functions
        assertTrue(unknown.isEmpty(), "fixtures name functions neither registered nor pending: ${unknown.sorted()}")
    }

    @Test
    fun noFunctionIsBothRegisteredAndPending() {
        val both = Registry.functions.keys intersect pending.functions
        assertTrue(both.isEmpty(), "registered and still pending (remove from conformance-pending.json): ${both.sorted()}")
    }

    @Test
    fun everyRegisteredOrPendingFunctionHasAFixture() {
        val orphans = (Registry.functions.keys + pending.functions) - fixtureFunctions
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

    private sealed interface Outcome {
        data class Value(val value: JsonElement) : Outcome
        data class Error(val error: JsonObject) : Outcome
    }

    /** An exception listed in [Registry.errors] becomes its neutral form; any other propagates. */
    private fun run(fn: (JsonElement) -> JsonElement, input: JsonElement): Outcome =
        try {
            Outcome.Value(fn(input))
        } catch (e: Exception) {
            val mapper = Registry.errors.firstOrNull { it.first.isInstance(e) }?.second ?: throw e
            Outcome.Error(mapper(e))
        }

    private fun mismatch(case: Fixtures.Case, outcome: Outcome): String? = when {
        case.expected != null -> when (outcome) {
            is Outcome.Error -> "expected ${case.expected}, got error ${outcome.error}"
            is Outcome.Value -> if (JsonCompare.equal(case.expected, outcome.value)) null else "expected ${case.expected}, got ${outcome.value}"
        }
        else -> when (outcome) {
            is Outcome.Value -> "expected error ${case.error}, got ${outcome.value}"
            is Outcome.Error -> if (JsonCompare.equal(case.error!!, outcome.error)) null else "expected error ${case.error}, got error ${outcome.error}"
        }
    }
}
