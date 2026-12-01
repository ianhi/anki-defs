package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.server.respondJson
import io.ktor.server.routing.Route
import io.ktor.server.routing.get
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject

/** Port of `routes/common.py` `register`: the routes every backend shares. */
fun Route.commonRoutes(platform: String) {
    get("/api/health") {
        call.respondJson(buildJsonObject { put("status", JsonPrimitive("ok")) })
    }
    get("/api/platform") {
        call.respondJson(buildJsonObject { put("platform", JsonPrimitive(platform)) })
    }
}
