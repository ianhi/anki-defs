package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.server.respondJson
import io.ktor.server.routing.Route
import io.ktor.server.routing.get
import kotlinx.serialization.Serializable

/** `GET /api/health` body. */
@Serializable
private data class Health(val status: String = "ok")

/** `GET /api/platform` body. */
@Serializable
private data class PlatformInfo(val platform: String)

/** The routes every backend shares; matches `routes/common.py` `register`. */
fun Route.commonRoutes(platform: String) {
    get("/api/health") { call.respondJson(Health()) }
    get("/api/platform") { call.respondJson(PlatformInfo(platform)) }
}
