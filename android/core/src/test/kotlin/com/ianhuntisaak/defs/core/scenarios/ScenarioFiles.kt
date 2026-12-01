package com.ianhuntisaak.defs.core.scenarios

import com.ianhuntisaak.defs.core.conformance.Fixtures
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import java.io.File

/**
 * `{"$fixture": "<file>#<case name>", "$path": "<dotted key>"}`: the string found in that
 * conformance fixture case's `expected`, so a prompt is never copied into a scenario.
 */
data class FixtureReference(val file: String, val caseName: String, val path: List<String>) {
    /** The referenced string; a missing case or a non-string is a [ScenarioFormatError]. */
    fun resolve(root: File = Fixtures.root): String {
        fun refuse(why: String): Nothing = throw ScenarioFormatError("\$fixture $file#$caseName: $why")
        val case = Fixtures.load(File(root, file)).cases.singleOrNull { it.name == caseName } ?: refuse("no unique case")
        val expected = (case.expectation as? Fixtures.Expectation.Value)?.value ?: refuse("the case expects an error")
        val found = path.fold(expected) { value, key -> (value as? JsonObject)?.get(key) ?: refuse("no key '$key'") }
        return (found as? JsonPrimitive)?.takeIf { it.isString }?.content ?: refuse("not a string (add a \$path)")
    }

    companion object {
        fun fromJson(ref: JsonObject): FixtureReference {
            val unknown = ref.keys - setOf("\$fixture", "\$path")
            val target = ref.stringOrNull("\$fixture")
            if (unknown.isNotEmpty() || target == null) throw ScenarioFormatError("not a \$fixture reference: $ref")
            val path = ref.stringOrNull("\$path").orEmpty().split('.').filter(String::isNotEmpty)
            return FixtureReference(target.substringBefore('#'), target.substringAfter('#', ""), path)
        }
    }
}

/** Where the scenarios live and how a file becomes a [Scenario]. */
object ScenarioFiles {
    val directory: File = File(Fixtures.root, "routes")

    private val json = Json // strict: an unknown key anywhere is an error

    fun paths(): List<File> = directory.listFiles { f -> f.extension == "json" }.orEmpty().sortedBy { it.name }

    fun load(file: File): Scenario = parse(file.readText(), file.nameWithoutExtension)

    /** Decodes [text]; the scenario's `name` must equal [expectedName] (its file name without `.json`). */
    fun parse(text: String, expectedName: String): Scenario {
        val scenario = try {
            json.decodeFromString<Scenario>(text)
        } catch (e: SerializationException) {
            throw ScenarioFormatError("$expectedName.json: ${e.message}")
        } catch (e: IllegalArgumentException) {
            throw ScenarioFormatError("$expectedName.json: ${e.message}")
        }
        if (scenario.name != expectedName) throw ScenarioFormatError("$expectedName.json: name must equal the file name")
        return scenario
    }
}
