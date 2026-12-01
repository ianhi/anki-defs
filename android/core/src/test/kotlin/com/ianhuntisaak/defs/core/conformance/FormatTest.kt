package com.ianhuntisaak.defs.core.conformance

import kotlinx.serialization.json.Json
import java.io.File
import kotlin.io.path.createTempDirectory
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertTrue

/** The Kotlin loader refuses what the Python loader refuses (`test_conformance.py`). */
class FormatTest {
    private val dir: File = createTempDirectory("fixtures").toFile()

    private fun write(body: String): File =
        File(dir, "area").apply { mkdirs() }.resolve("f.json").apply { writeText(body) }

    private fun case(body: String) = """{"function":"m.f","description":"d","cases":[$body]}"""

    @Test
    fun malformedFixturesAreRefused() {
        listOf(
            """{"function":"m.f","description":"d","cases":[]}""",
            """{"function":"m.f","cases":[{"name":"a","input":1,"expected":1}]}""",
            case("""{"name":"a","input":1}"""),
            case("""{"name":"a","input":1,"expected":1,"error":{"kind":"value_error"}}"""),
            case("""{"name":"a","input":1,"expect":1}"""),
            case("""{"name":"","input":1,"expected":1}"""),
            case("""{"name":"a","input":1,"error":{"status":400}}"""),
            case("""{"name":"a","input":1,"expected":1},{"name":"a","input":2,"expected":2}"""),
        ).forEach { body -> assertFailsWith<Fixtures.FormatError>(body) { Fixtures.load(write(body)) } }
    }

    @Test
    fun routesAndSchemaAreNotFixtures() {
        listOf("routes", "schema", "headwords").forEach { File(dir, it).mkdirs(); File(dir, "$it/x.json").writeText("{}") }
        File(dir, "port-map.json").writeText("{}")
        assertEquals(listOf("headwords"), Fixtures.paths(dir).map { it.parentFile.name })
    }

    @Test
    fun jsonEqualityRules() {
        fun eq(a: String, b: String) = JsonCompare.equal(Json.parseToJsonElement(a), Json.parseToJsonElement(b))
        assertTrue(eq("0.30000000000000004", "0.3"))
        assertTrue(eq("1", "1.0"))
        assertFalse(eq("true", "1"))
        assertFalse(eq("\"1\"", "1"))
        assertFalse(eq("""{"a":1}""", """{"a":1,"b":2}"""))
        assertFalse(eq("""["a","b"]""", """["b","a"]"""))
        assertTrue(eq("null", "null"))
        assertFalse(eq("null", "0"))
    }
}
