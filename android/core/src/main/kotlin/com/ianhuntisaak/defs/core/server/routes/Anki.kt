package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.anki.AnkiEngine
import com.ianhuntisaak.defs.core.anki.AnkiUnavailable
import com.ianhuntisaak.defs.core.server.respondError
import com.ianhuntisaak.defs.core.server.respondJson
import io.ktor.http.HttpStatusCode
import io.ktor.server.routing.Route
import io.ktor.server.routing.get
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable

/** `GET /api/anki/decks` body. */
@Serializable
private data class DecksResponse(val decks: List<String>)

/** The Anki routes; matches `routes/anki.py`, with routes added as they are ported (`android/route-status.json`). */
fun Route.ankiRoutes(anki: AnkiEngine) {
    get("/api/anki/decks") {
        // Python answers RuntimeError/ValueError with 500 {"error"}; AnkiUnavailable is that case.
        try {
            call.respondJson(DecksResponse(withContext(Dispatchers.IO) { anki.decks() }))
        } catch (e: AnkiUnavailable) {
            call.respondError(HttpStatusCode.InternalServerError, e.message ?: "Anki is unavailable")
        }
    }

    get("/api/anki/status") {
        call.respondJson(withContext(Dispatchers.IO) { anki.status() })
    }
}
