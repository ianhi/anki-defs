package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.ai.providers.CompletionReply
import com.ianhuntisaak.defs.core.anki.FakeModel
import com.ianhuntisaak.defs.core.anki.FakeNote
import com.ianhuntisaak.defs.core.anki.FakeTransport
import com.ianhuntisaak.defs.core.cost.ScriptedProvider
import com.ianhuntisaak.defs.core.settings.SettingsPatch
import io.ktor.client.request.post
import io.ktor.client.request.setBody
import io.ktor.client.statement.bodyAsText
import io.ktor.http.ContentType
import io.ktor.http.contentType
import io.ktor.server.testing.testApplication
import kotlinx.coroutines.runBlocking
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

/** The money rule of the story route: one tap is at most one paid call plus its one repair. */
class StoryRouteTest {
    private val request = """{"deck":"Default","lengthWords":80,"targetKnownPct":90,"level":"A2"}"""

    private fun studiedDeck() = FakeTransport(
        models = mutableMapOf("Basic" to FakeModel(mutableListOf("Front", "Back"))),
        notes = (0 until 40).map { FakeNote(500L + it, "Default", "Basic", mapOf("Front" to "ক${(0x985 + it).toChar()}", "Back" to "x"), studied = true) },
    )

    private fun storyAfterEveryReplyIsMalformed(): Pair<Int, String> {
        val provider = ScriptedProvider { CompletionReply("{not json", ScriptedProvider.PRICED) }
        val deps = testDeps(studiedDeck(), provider = provider)
        runBlocking { deps.backend.settings.save(SettingsPatch(openRouterApiKey = "sk-or-test")) }
        var body = ""
        testApplication {
            application(buildServer(deps))
            body = authorizedClient().post("/api/reader/story") {
                contentType(ContentType.Application.Json)
                setBody(request)
            }.bodyAsText()
        }
        return provider.requests.size to body
    }

    @Test
    fun aStoryRequestMakesAtMostTwoPaidCallsWhateverTheModelReplies() {
        val (calls, body) = storyAfterEveryReplyIsMalformed()
        assertEquals(2, calls)
        assertTrue("The model's reply was not a story" in body, body)
    }
}
