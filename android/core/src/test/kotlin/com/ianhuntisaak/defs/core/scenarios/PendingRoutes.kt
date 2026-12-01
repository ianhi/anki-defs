package com.ianhuntisaak.defs.core.scenarios

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import java.io.File

/** A contract route such as `GET /api/anki/notes/:id`: a method and path segments, `:name` matching any one segment. */
data class RoutePattern(val method: String, val segments: List<String>) {
    fun matches(request: ScenarioRequest): Boolean =
        method == request.method.name && segments.matchesPath(request.path.substringBefore('?').split('/').filter(String::isNotEmpty))

    private fun List<String>.matchesPath(path: List<String>) =
        size == path.size && indices.all { this[it].startsWith(":") || this[it] == path[it] }

    companion object {
        fun parse(route: String): RoutePattern {
            val (method, path) = route.split(' ', limit = 2)
            return RoutePattern(method, path.split('/').filter(String::isNotEmpty))
        }
    }
}

@Serializable
private class RouteStatusFile(val pending: List<String>)

/**
 * The routes `android/route-status.json` still lists as pending. A scenario that sends any step to
 * one of them cannot pass yet and is skipped, naming the route.
 */
class PendingRoutes(private val routes: List<Pair<String, RoutePattern>>) {
    /** The pending routes [scenario]'s steps reach, as written in `route-status.json`. */
    fun touchedBy(scenario: Scenario): List<String> =
        scenario.steps.flatMap { step -> routes.filter { (_, pattern) -> pattern.matches(step.request) }.map { it.first } }.distinct()

    companion object {
        private val json = Json { ignoreUnknownKeys = true }

        fun load(file: File = File(System.getProperty("defs.repoRoot"), "android/route-status.json")): PendingRoutes =
            of(json.decodeFromString<RouteStatusFile>(file.readText()).pending)

        fun of(pending: List<String>) = PendingRoutes(pending.map { it to RoutePattern.parse(it) })
    }
}
