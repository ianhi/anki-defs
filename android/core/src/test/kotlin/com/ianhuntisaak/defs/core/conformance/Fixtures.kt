package com.ianhuntisaak.defs.core.conformance

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import java.io.File

/**
 * Loads and validates conformance fixtures (`shared/conformance/<area>/<function>.json`), with the
 * same rules as the Python runner (`python-server/tests/conformance/runner.py`). Format:
 * `shared/DOCS/conformance.md`.
 */
object Fixtures {
    private val NON_FIXTURE_AREAS = setOf("routes", "schema")
    private val FILE_KEYS = setOf("function", "description", "cases")
    private val CASE_KEYS = setOf("name", "input", "expected", "error", "comment")

    class FormatError(message: String) : IllegalArgumentException(message)

    /** What a case demands: a returned value or a neutral error (`{"kind": …}`). */
    sealed interface Expectation {
        data class Value(val value: JsonElement) : Expectation
        data class Error(val error: JsonObject) : Expectation
    }

    data class Case(val function: String, val name: String, val input: JsonElement, val expectation: Expectation)

    data class Fixture(val file: File, val function: String, val cases: List<Case>)

    val root: File = File(System.getProperty("defs.sharedDir"), "conformance")

    fun paths(root: File = this.root): List<File> =
        root.listFiles().orEmpty()
            .filter { it.isDirectory && it.name !in NON_FIXTURE_AREAS }
            .flatMap { area -> area.listFiles { f -> f.isFile && f.extension == "json" }.orEmpty().toList() }
            .sortedBy { it.path }

    fun loadAll(root: File = this.root): List<Fixture> = paths(root).map(::load)

    fun load(file: File): Fixture {
        val raw = Json.parseToJsonElement(file.readText())
        if (raw !is JsonObject || raw.keys != FILE_KEYS) fail(file, "needs exactly the keys ${FILE_KEYS.sorted()}")
        val function = raw.string("function") ?: fail(file, "'function' must be a string")
        raw.string("description") ?: fail(file, "'description' must be a string")
        val cases = raw["cases"] as? JsonArray
        if (cases == null || cases.isEmpty()) fail(file, "'cases' must be a non-empty list")
        val parsed = cases.map { parseCase(file, function, it) }
        val duplicates = parsed.groupBy { it.name }.filterValues { it.size > 1 }.keys
        if (duplicates.isNotEmpty()) fail(file, "duplicate case names ${duplicates.sorted()}")
        return Fixture(file, function, parsed)
    }

    private fun parseCase(file: File, function: String, raw: JsonElement): Case {
        if (raw !is JsonObject) fail(file, "a case must be an object")
        val unknown = raw.keys - CASE_KEYS
        if (unknown.isNotEmpty()) fail(file, "unknown case keys ${unknown.sorted()}")
        val name = raw.string("name")
        if (name.isNullOrEmpty()) fail(file, "every case needs a non-empty 'name'")
        val input = raw["input"] ?: fail(file, "case '$name' has no 'input'")
        if (("expected" in raw) == ("error" in raw)) fail(file, "case '$name' needs exactly one of expected/error")
        val expectation = raw["error"]?.let {
            if (it !is JsonObject || it.string("kind") == null) fail(file, "case '$name' 'error' needs a string 'kind'")
            Expectation.Error(it)
        } ?: Expectation.Value(raw.getValue("expected"))
        return Case(function, name, input, expectation)
    }

    private fun JsonObject.string(key: String): String? =
        (this[key] as? JsonPrimitive)?.takeIf { it.isString }?.contentOrNull

    private fun fail(file: File, message: String): Nothing = throw FormatError("$file: $message")
}
