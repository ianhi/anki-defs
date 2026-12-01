package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.anki.AnkiEngine
import com.ianhuntisaak.defs.core.anki.FakeTransport
import io.ktor.client.request.get
import io.ktor.client.statement.bodyAsText
import io.ktor.http.HttpStatusCode
import io.ktor.server.testing.testApplication
import kotlin.test.Test
import kotlin.test.assertEquals

class AnkiRoutesTest {
    private val transport = FakeTransport(decks = mutableListOf("Default", "Bangla::Chat"))
    private fun deps() = ServerDeps("android", { null }, AnkiEngine(transport))

    @Test
    fun decksAndStatusWhenConnected() = testApplication {
        application(buildServer(deps()))
        assertEquals("""{"decks":["Default","Bangla::Chat"]}""", client.get("/api/anki/decks").bodyAsText())
        assertEquals("""{"connected":true}""", client.get("/api/anki/status").bodyAsText())
    }

    @Test
    fun unreachableCollection() = testApplication {
        transport.unavailable = true
        application(buildServer(deps()))
        assertEquals("""{"connected":false}""", client.get("/api/anki/status").bodyAsText())
        val decks = client.get("/api/anki/decks")
        assertEquals(HttpStatusCode.InternalServerError, decks.status)
        assertEquals("""{"error":"AnkiDroid is not reachable"}""", decks.bodyAsText())
    }
}
