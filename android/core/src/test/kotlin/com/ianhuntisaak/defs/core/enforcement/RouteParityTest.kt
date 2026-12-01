package com.ianhuntisaak.defs.core.enforcement

import com.ianhuntisaak.defs.core.anki.AnkiEngine
import com.ianhuntisaak.defs.core.anki.FakeTransport
import com.ianhuntisaak.defs.core.server.ServerDeps
import com.ianhuntisaak.defs.core.server.buildServer
import io.ktor.server.application.plugin
import io.ktor.server.routing.HttpMethodRouteSelector
import io.ktor.server.routing.PathSegmentConstantRouteSelector
import io.ktor.server.routing.PathSegmentParameterRouteSelector
import io.ktor.server.routing.PathSegmentTailcardRouteSelector
import io.ktor.server.routing.RootRouteSelector
import io.ktor.server.routing.RoutingNode
import io.ktor.server.routing.RoutingRoot
import io.ktor.server.routing.TrailingSlashRouteSelector
import io.ktor.server.testing.testApplication
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import java.io.File
import kotlin.test.Test
import kotlin.test.assertTrue

/**
 * The routes Kotlin registers equal `shared/api-routes.json` minus `android/route-status.json`
 * (`excluded`: permanent, with a reason; `pending`: not yet ported, only shrinks). Ktor `{name}`
 * parameters compare as `:name`, so Kotlin routes use the Python parameter names.
 */
class RouteParityTest {
    private val repo = File(System.getProperty("defs.repoRoot"))

    private val contract: Set<String> =
        (Json.parseToJsonElement(File(repo, "shared/api-routes.json").readText()) as JsonObject)
            .getValue("groups").jsonObject.values
            .flatMap { it.jsonArray }
            .map { r -> "${r.jsonObject.getValue("method").jsonPrimitive.content} ${r.jsonObject.getValue("path").jsonPrimitive.content}" }
            .toSet()

    private val status = Json.parseToJsonElement(File(repo, "android/route-status.json").readText()).jsonObject
    private val excluded = status.getValue("excluded").jsonArray.map { it.jsonObject.getValue("route").jsonPrimitive.content }.toSet()
    private val pending = status.getValue("pending").jsonArray.map { it.jsonPrimitive.content }.toSet()
    private val frozen = status.getValue("frozen").jsonPrimitive.boolean

    private fun registered(): Set<String> {
        lateinit var root: RoutingNode
        testApplication {
            application(buildServer(ServerDeps("android", { null }, AnkiEngine(FakeTransport()))))
            application { root = plugin(RoutingRoot) }
            startApplication()
        }
        return endpoints(root).filter { it.substringAfter(' ').startsWith("/api/") }.toSet()
    }

    @Test
    fun registeredRoutesMatchTheContract() {
        val routes = registered()
        val extra = routes - contract
        val missing = contract - routes - excluded - pending
        val stillListed = routes intersect (excluded + pending)
        assertTrue(extra.isEmpty(), "routes not in shared/api-routes.json: ${extra.sorted()}")
        assertTrue(missing.isEmpty(), "contract routes neither registered nor listed in route-status.json: ${missing.sorted()}")
        assertTrue(stillListed.isEmpty(), "registered but still listed in route-status.json: ${stillListed.sorted()}")
    }

    @Test
    fun statusListsNameRealRoutesOnce() {
        val unknown = (excluded + pending) - contract
        assertTrue(unknown.isEmpty(), "route-status.json names routes not in the contract: ${unknown.sorted()}")
        assertTrue((excluded intersect pending).isEmpty(), "a route is both excluded and pending")
    }

    @Test
    fun frozenStatusHasNoPending() {
        assertTrue(!frozen || pending.isEmpty(), "route-status.json is frozen: port ${pending.sorted()}")
    }

    companion object {
        /** `METHOD /path` for every handler under [node]; Ktor `{name}` becomes `:name`. */
        fun endpoints(node: RoutingNode, segments: List<String> = emptyList()): List<String> {
            val here = when (val selector = node.selector) {
                is RootRouteSelector, is TrailingSlashRouteSelector -> segments
                is PathSegmentConstantRouteSelector -> segments + selector.value
                is PathSegmentParameterRouteSelector -> segments + ":${selector.name}"
                is PathSegmentTailcardRouteSelector -> segments + ":${selector.name}..."
                is HttpMethodRouteSelector -> return listOf("${selector.method.value} /${segments.joinToString("/")}")
                else -> error("RouteParityTest does not know selector ${selector::class.simpleName} ($node)")
            }
            return node.children.flatMap { endpoints(it, here) }
        }
    }
}
