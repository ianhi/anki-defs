package com.ianhuntisaak.defs.core.conformance

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import java.io.File
import kotlin.test.Test
import kotlin.test.assertTrue

/**
 * `shared/conformance/port-map.json` agrees with the Kotlin tree: a `ported` module's files all
 * exist, a `partial` one's at least one, a `pending` one's none (a port that lands must update
 * its status). Module coverage is checked on the Python side (`test_port_map.py`).
 */
class PortMapTest {
    private val repo = File(System.getProperty("defs.repoRoot"))
    private val roots = mapOf(
        "\$core/" to "android/core/src/main/kotlin/com/ianhuntisaak/defs/core/",
        "\$app/" to "android/app/src/main/kotlin/com/ianhuntisaak/defs/",
    )

    private fun resolve(path: String): File {
        val (prefix, dir) = roots.entries.first { path.startsWith(it.key) }
        return File(repo, dir + path.removePrefix(prefix))
    }

    @Test
    fun statusesMatchTheTree() {
        val modules = Json.parseToJsonElement(File(repo, "shared/conformance/port-map.json").readText())
            .jsonObject.getValue("modules").jsonObject
        val problems = modules.mapNotNull { (module, raw) ->
            val entry = raw.jsonObject
            val status = entry.getValue("status").jsonPrimitive.content
            val files = (entry["kotlin"] as? JsonArray).orEmpty().map { it.jsonPrimitive.content }
            val existing = files.filter { resolve(it).isFile }
            when (status) {
                "ported" -> (files - existing.toSet()).takeIf { it.isNotEmpty() }?.let { "$module is ported but missing $it" }
                "partial" -> "$module is partial but none of $files exists".takeIf { existing.isEmpty() }
                "pending" -> "$module is pending but $existing exist: mark it partial or ported".takeIf { existing.isNotEmpty() }
                "excluded" -> null
                else -> "$module has unknown status $status"
            }
        }
        assertTrue(problems.isEmpty(), problems.joinToString("\n"))
    }
}
