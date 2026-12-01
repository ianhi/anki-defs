package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.db.PendingCard
import com.ianhuntisaak.defs.core.db.SessionCard
import com.ianhuntisaak.defs.core.db.SessionCards
import com.ianhuntisaak.defs.core.db.UsageLog
import com.ianhuntisaak.defs.core.server.ClientError
import com.ianhuntisaak.defs.core.server.receiveJson
import com.ianhuntisaak.defs.core.server.respondJson
import io.ktor.server.application.ApplicationCall
import io.ktor.server.routing.Route
import io.ktor.server.routing.delete
import io.ktor.server.routing.get
import io.ktor.server.routing.post
import kotlinx.serialization.Serializable

/** The `{"success": …}` body most session routes answer with. */
@Serializable
private data class Success(val success: Boolean = true)

/** `POST …/promote` success body. */
@Serializable
private data class Promoted(val card: SessionCard, val success: Boolean = true)

/** `POST …/promote` request; `0` stands for "missing", as Python's falsy check does. */
@Serializable
private data class PromoteRequest(val noteId: Long = 0)

/** Page size bounds of `GET /api/session/history`. */
private const val DEFAULT_LIMIT = 50
private const val MAX_LIMIT = 200

/**
 * The session routes: cards added in this session, the pending queue, history and the usage
 * totals. Matches `routes/session.py`.
 */
fun Route.sessionRoutes(cards: SessionCards, usage: UsageLog) {
    get("/api/session") { call.respondJson(cards.state()) }

    post("/api/session/cards") {
        val card = call.receiveJson<SessionCard>()
        requireIdAndWord(card.id, card.word)
        cards.add(card)
        call.respondJson(Success())
    }
    delete("/api/session/cards/{id}") { call.respondJson(Success(cards.remove(call.pathId()))) }

    post("/api/session/pending") {
        val card = call.receiveJson<PendingCard>()
        requireIdAndWord(card.id, card.word)
        cards.addPending(card)
        call.respondJson(Success())
    }
    delete("/api/session/pending/{id}") { call.respondJson(Success(cards.removePending(call.pathId()))) }

    post("/api/session/pending/{id}/promote") {
        val noteId = call.receiveJson<PromoteRequest>().noteId
        if (noteId == 0L) throw ClientError(400, "noteId is required")
        val card = cards.promote(call.pathId(), noteId) ?: throw ClientError(404, "Pending card not found")
        call.respondJson(Promoted(card))
    }

    post("/api/session/clear") {
        cards.clearAll()
        call.respondJson(Success())
    }

    get("/api/session/usage") { call.respondJson(usage.totals()) }
    post("/api/session/usage/reset") {
        usage.clear()
        call.respondJson(Success())
    }

    get("/api/session/history") {
        val query = call.request.queryParameters
        // Python falls back to the defaults when either number is malformed.
        val (limit, offset) = pageOf(query["limit"], query["offset"])
        call.respondJson(cards.searchHistory(query["q"], limit, offset))
    }
}

/** The page asked for; a malformed number sends the whole request back to the first default page, as in Python. */
private fun pageOf(limit: String?, offset: String?): Pair<Int, Int> {
    val first = DEFAULT_LIMIT to 0
    val size = limit?.let { it.toIntOrNull() ?: return first }
    val skip = offset?.let { it.toIntOrNull() ?: return first }
    return (size ?: DEFAULT_LIMIT).coerceIn(1, MAX_LIMIT) to (skip ?: 0).coerceAtLeast(0)
}

private fun ApplicationCall.pathId(): String =
    checkNotNull(parameters["id"]) { "route has an {id}" }

private fun requireIdAndWord(id: String, word: String) {
    if (id.isEmpty() || word.isEmpty()) throw ClientError(400, "id and word are required")
}
