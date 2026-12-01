package com.ianhuntisaak.defs.core.anki

import kotlinx.serialization.Serializable

/** `GET /api/anki/status` body. */
@Serializable
data class AnkiStatus(val connected: Boolean)

/**
 * The one implementation of the Anki backend over a transport; matches `anki_engine.AnkiEngine`.
 * Methods are added as their routes are ported.
 */
class AnkiEngine(private val transport: AnkiTransport) {
    fun getDecks(): List<String> = transport.deckNames()

    /**
     * Whether the collection is reachable. Python's `get_status` also refreshes the word cache
     * (free); that part is ported with `WordCache` (M8).
     */
    fun getStatus(): AnkiStatus {
        val connected = try {
            transport.isConnected()
        } catch (_: AnkiUnavailable) {
            false
        }
        return AnkiStatus(connected)
    }
}
