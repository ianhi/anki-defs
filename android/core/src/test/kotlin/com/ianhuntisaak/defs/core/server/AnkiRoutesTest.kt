package com.ianhuntisaak.defs.core.server

import kotlinx.coroutines.runBlocking
import com.ianhuntisaak.defs.core.settings.SettingsPatch
import com.ianhuntisaak.defs.core.cost.ScriptedProvider
import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.ai.providers.CompletionReply
import com.ianhuntisaak.defs.core.anki.FakeTransport
import com.ianhuntisaak.defs.core.anki.FakeModel
import io.ktor.client.request.get
import io.ktor.client.request.post
import io.ktor.client.request.setBody
import io.ktor.client.statement.bodyAsText
import io.ktor.http.ContentType
import io.ktor.http.HttpStatusCode
import io.ktor.http.contentType
import io.ktor.server.testing.testApplication
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

class AnkiRoutesTest {
    private val transport = FakeTransport(decks = mutableListOf("Default", "Bangla::Chat"))
    private fun deps() = testDeps(transport)

    @Test
    fun decksAndStatusWhenConnected() = testApplication {
        application(buildServer(deps()))
        val client = authorizedClient()
        assertEquals("""{"decks":["Default","Bangla::Chat"]}""", client.get("/api/anki/decks").bodyAsText())
        assertEquals("""{"connected":true}""", client.get("/api/anki/status").bodyAsText())
    }

    @Test
    fun unreachableCollection() = testApplication {
        transport.unavailable = true
        application(buildServer(deps()))
        val client = authorizedClient()
        assertEquals("""{"connected":false}""", client.get("/api/anki/status").bodyAsText())
        val decks = client.get("/api/anki/decks")
        assertEquals(HttpStatusCode.InternalServerError, decks.status)
        assertEquals("""{"error":"AnkiDroid is not reachable"}""", decks.bodyAsText())
    }

    private suspend fun io.ktor.client.HttpClient.postJson(path: String, body: String) =
        post(path) { contentType(ContentType.Application.Json); setBody(body) }

    private val vocabBody = """{"deck":"Default","cardType":"vocab","word":"w","definition":"d","example":"e **w**"}"""

    @Test
    fun existingNoteTypeNeedingFieldsAsksForConfirmation() = testApplication {
        transport.models["anki-defs-bn-IN"] = FakeModel(mutableListOf("Word"))
        application(buildServer(deps()))
        val client = authorizedClient()
        val response = client.postJson("/api/anki/notes", vocabBody)
        assertEquals(HttpStatusCode.Conflict, response.status)
        assertTrue(""""migrationRequired":true""" in response.bodyAsText())
        assertTrue(transport.notes.isEmpty())
        val approved = client.postJson("/api/anki/notes", vocabBody.replace("""{"deck""", """{"approveMigration":true,"deck"""))
        assertEquals(HttpStatusCode.OK, approved.status)
    }

    @Test
    fun clozeWithoutMarkedWordIsRefusedBeforeAnythingIsWritten() = testApplication {
        application(buildServer(deps()))
        val client = authorizedClient()
        val response = client.postJson("/api/anki/notes", """{"deck":"Default","cardType":"cloze","word":"w","example":"nothing marked"}""")
        assertEquals(HttpStatusCode.BadRequest, response.status)
        assertTrue(transport.models.isEmpty())
    }

    private val mcCloze = """{"deck":"Default","cardType":"mcCloze","word":"w","definition":"d","example":"a **w**"}"""

    private fun withReply(text: String): Pair<ServerDeps, ScriptedProvider> {
        val provider = ScriptedProvider { CompletionReply(text, ScriptedProvider.PRICED) }
        val deps = testDeps(transport, provider = provider)
        runBlocking { deps.backend.settings.save(SettingsPatch(openRouterApiKey = "sk-or-v1-test0000")) }
        return deps to provider
    }

    @Test
    fun multipleChoiceMakesOnePaidCallBeforeTheNote() = testApplication {
        val (deps, provider) = withReply("""{"distractors":[{"word":"a","definition":"1"},{"word":"b","definition":"2"},{"word":"c","definition":"3"}]}""")
        application(buildServer(deps))
        val client = authorizedClient()
        assertEquals(HttpStatusCode.OK, client.postJson("/api/anki/notes", mcCloze).status)
        assertEquals(1, provider.requests.size)
        val fields = transport.notes.values.single().fields
        assertEquals(listOf("a", "b", "c"), listOf(1, 2, 3).map { fields.getValue("Distractor$it") })
    }

    @Test
    fun unusableDistractorsAreA502AndWriteNothing() = testApplication {
        val (deps, provider) = withReply("""{"distractors":[{"word":"a","definition":"1"}]}""")
        application(buildServer(deps))
        val client = authorizedClient()
        assertEquals(HttpStatusCode.BadGateway, client.postJson("/api/anki/notes", mcCloze).status)
        assertEquals(1, provider.requests.size)
        assertTrue(transport.notes.isEmpty())
    }

    @Test
    fun aMissingKeyOnAMultipleChoiceCardIsAnAnswerNotACrash() = testApplication {
        val provider = ScriptedProvider { error("no call may be made without a key") }
        application(buildServer(testDeps(transport, provider = provider)))
        val response = authorizedClient().postJson("/api/anki/notes", mcCloze)
        assertEquals(HttpStatusCode.InternalServerError, response.status)
        assertEquals("""{"error":"OpenRouter API key not configured"}""", response.bodyAsText())
        assertTrue(provider.requests.isEmpty())
        assertTrue(transport.notes.isEmpty())
    }

    @Test
    fun requestsAreValidatedInPythonsOrder() = testApplication {
        application(buildServer(deps()))
        val client = authorizedClient()
        assertEquals("""{"error":"deck is required"}""", client.postJson("/api/anki/notes", "{}").bodyAsText())
        assertEquals("""{"error":"Invalid cardType: x"}""", client.postJson("/api/anki/notes", """{"deck":"d","cardType":"x"}""").bodyAsText())
        assertEquals("""{"error":"Query is required"}""", client.postJson("/api/anki/search", "").bodyAsText())
        assertEquals("""{"error":"modelName is required"}""", client.postJson("/api/anki/update-templates", "{}").bodyAsText())
        assertEquals(HttpStatusCode.NotFound, client.get("/api/anki/notes/abc").status)
    }

    @Test
    fun aFailingProviderIsCalledOnceForAMergeAndItsMessageIsTheAnswer() = testApplication {
        val provider = ScriptedProvider { throw AiRequestException.Rejected(500, "upstream failure") }
        val deps = testDeps(transport, provider = provider)
        runBlocking { deps.backend.settings.save(SettingsPatch(openRouterApiKey = "sk-or-v1-test0000")) }
        application(buildServer(deps))
        val response = authorizedClient().postJson("/api/anki/merge-templates", """{"current":"<b>one</b>","proposed":"<i>two</i>"}""")
        assertEquals(HttpStatusCode.InternalServerError, response.status)
        assertTrue("upstream failure" in response.bodyAsText())
        assertEquals(1, provider.requests.size)
    }
}
