package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.cost.BreakerStatus
import com.ianhuntisaak.defs.core.db.UsageRange
import com.ianhuntisaak.defs.core.db.dashboard
import com.ianhuntisaak.defs.core.server.respondJson
import com.ianhuntisaak.defs.core.shared.PricePerMillion
import io.ktor.http.HttpStatusCode
import io.ktor.server.routing.Route
import io.ktor.server.routing.get
import io.ktor.server.routing.post
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable

/** `POST /api/ai/circuit/reset` body. */
@Serializable
private data class CircuitReset(val ok: Boolean, val status: BreakerStatus)

/** `GET /api/usage/series` with a range the dashboard does not offer. */
@Serializable
private data class InvalidRange(val error: String, val valid: List<String>)

/** `GET /api/models/prices` body; [updatedAt] is Unix seconds, null while only registry prices are in use. */
@Serializable
private data class ModelPricesResponse(val prices: Map<String, PricePerMillion>, val updatedAt: Double?)

private const val MILLIS_PER_SECOND = 1000.0

/**
 * The cost-guard routes behind the Usage dashboard and the breaker banner, and the model
 * prices. None makes a paid call. Matches `routes/usage.py` and `/api/models/prices` of
 * `routes/common.py`.
 */
fun Route.usageRoutes(backend: Backend) {
    get("/api/ai/circuit") { call.respondJson(backend.circuit.status()) }

    post("/api/ai/circuit/reset") {
        // The marker keeps a restart from reseeding the cleared latch from older usage.
        backend.usageLog.markBreakerReset()
        backend.circuit.reset()
        call.respondJson(CircuitReset(ok = true, status = backend.circuit.status()))
    }

    get("/api/usage/series") {
        val name = call.request.queryParameters["range"] ?: UsageRange.Day.wire
        val range = UsageRange.fromWire(name)
        if (range == null) {
            val valid = UsageRange.entries.map { it.wire }
            call.respondJson(InvalidRange("invalid range '$name'", valid), HttpStatusCode.BadRequest)
        } else {
            call.respondJson(backend.usageLog.dashboard(range))
        }
    }

    get("/api/models/prices") {
        // Free metadata refresh, at most one attempt per five minutes (see the gateway).
        backend.gateway.refreshModelPricesIfStale()
        val settings = withContext(Dispatchers.IO) { backend.settings.settings() }
        val chosen = listOf(settings.openRouterModel, settings.openRouterVisionModel).filter { it.isNotEmpty() }
        call.respondJson(
            ModelPricesResponse(
                prices = backend.prices.current(chosen),
                updatedAt = backend.prices.updatedAt?.let { it.toEpochMilliseconds() / MILLIS_PER_SECOND },
            ),
        )
    }
}
