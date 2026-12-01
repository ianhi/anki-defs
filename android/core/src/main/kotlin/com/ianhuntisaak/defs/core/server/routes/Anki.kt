package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.anki.AnkiEngine
import com.ianhuntisaak.defs.core.anki.AnkiStatus
import com.ianhuntisaak.defs.core.anki.AnkiUnavailable
import com.ianhuntisaak.defs.core.server.ResponseJson
import com.ianhuntisaak.defs.core.server.respondError
import com.ianhuntisaak.defs.core.server.respondJson
import io.ktor.http.HttpStatusCode
import io.ktor.server.routing.Route
import io.ktor.server.routing.get
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject

/** Port of `routes/anki.py`; routes are added as they are ported (`android/route-status.json`). */
fun Route.ankiRoutes(anki: AnkiEngine) {
    get("/api/anki/decks") {
        // Python answers RuntimeError/ValueError with 500 {"error"}; AnkiUnavailable is that case.
        val decks = try {
            withContext(Dispatchers.IO) { anki.getDecks() }
        } catch (e: AnkiUnavailable) {
            call.respondError(HttpStatusCode.InternalServerError, e.message ?: "Anki is unavailable")
            return@get
        }
        call.respondJson(buildJsonObject { put("decks", JsonArray(decks.map(::JsonPrimitive))) })
    }

    get("/api/anki/status") {
        val status = withContext(Dispatchers.IO) { anki.getStatus() }
        call.respondJson(ResponseJson.encodeToJsonElement(AnkiStatus.serializer(), status))
    }
}
