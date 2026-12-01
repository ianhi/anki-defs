package com.ianhuntisaak.defs.core.scenarios

import org.junit.jupiter.api.Assumptions.assumeTrue
import org.junit.jupiter.api.DynamicTest
import org.junit.jupiter.api.TestFactory
import kotlin.test.Test
import kotlin.test.assertTrue
import kotlin.test.fail

/**
 * Runs every scenario file in `shared/conformance/routes/` against the Kotlin app. A scenario that
 * reaches a route `android/route-status.json` still lists as pending is skipped, naming the route;
 * every other scenario must pass.
 */
class ScenarioTest {
    private val pending = PendingRoutes.load()

    @TestFactory
    fun scenarios(): List<DynamicTest> = ScenarioFiles.paths().map { file ->
        DynamicTest.dynamicTest(file.nameWithoutExtension) {
            val scenario = ScenarioFiles.load(file)
            val unported = pending.touchedBy(scenario)
            assumeTrue(unported.isEmpty(), "pending routes: $unported")
            val diffs = runScenario(scenario)
            if (diffs.isNotEmpty()) fail(diffs.joinToString("\n"))
        }
    }

    @Test
    fun scenariosExist() {
        assertTrue(ScenarioFiles.paths().size >= 6, "no scenarios found in ${ScenarioFiles.directory}")
    }
}
