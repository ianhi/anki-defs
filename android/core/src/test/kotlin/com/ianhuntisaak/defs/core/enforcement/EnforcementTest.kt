package com.ianhuntisaak.defs.core.enforcement

import java.io.File
import kotlin.test.Test
import kotlin.test.assertTrue

/** Applies [SourceRules] to every main source file of `:core` and `:app`. */
class EnforcementTest {
    private val android = File(System.getProperty("defs.repoRoot"), "android")

    private fun mainSources(): List<KotlinSource> =
        listOf("core/src/main", "app/src/main").flatMap { dir ->
            File(android, dir).walkTopDown().filter { it.isFile && it.extension == "kt" }
                .map { KotlinSource(it.relativeTo(android).invariantSeparatorsPath, it.readText()) }
                .toList()
        }

    @Test
    fun sourcesFollowTheRules() {
        val sources = mainSources()
        assertTrue(sources.any { it.path.endsWith("WebApp.kt") }, "no sources found under $android")
        val violations = sources.flatMap { source -> SourceRules.ALL.flatMap { rule -> rule(source) } }
        assertTrue(violations.isEmpty(), "enforcement violations:\n" + violations.joinToString("\n"))
    }
}
