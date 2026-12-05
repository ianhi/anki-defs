package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.ai.providers.CompletionReply
import com.ianhuntisaak.defs.core.anki.AnkiTransport
import com.ianhuntisaak.defs.core.anki.FakeTransport
import com.ianhuntisaak.defs.core.cost.ScriptedProvider
import com.ianhuntisaak.defs.core.server.routes.ChatStream
import com.ianhuntisaak.defs.core.server.routes.ChatStreamRequest
import com.ianhuntisaak.defs.core.settings.SettingsPatch
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertIs
import kotlin.time.Duration.Companion.hours

private const val VALID_CARD =
    """{"word": "বই", "definition": "book", "nativeDefinition": "x", "exampleSentence": "a **বই**", "sentenceTranslation": "a **book**", "meaningFound": true}"""

/** Provider replies for the chat stream, counted so a test can say how many paid calls happened. */
class ChatStreamTest {
    @Test
    fun anUnknownModeReadsAsTheDefaultNotABadRequest() {
        val body = requestJson.decodeFromString<ChatStreamRequest>("""{"newMessage":"x","mode":"bogus"}""")
        assertEquals(null, body.mode)
        val known = requestJson.decodeFromString<ChatStreamRequest>("""{"newMessage":"x","mode":"english-to-target"}""")
        assertEquals(com.ianhuntisaak.defs.core.prompts.ChatMode.EnglishToTarget, known.mode)
    }

    private fun backend(transport: AnkiTransport = FakeTransport(), vararg replies: String): Pair<Backend, ScriptedProvider> {
        val queue = ArrayDeque(replies.toList())
        val provider = ScriptedProvider { CompletionReply(queue.removeFirstOrNull() ?: error("an unexpected paid call"), ScriptedProvider.PRICED) }
        return testBackend(transport, provider).also { runBlocking { it.settings.save(SettingsPatch(openRouterApiKey = "sk-or-test")) } } to provider
    }

    private fun events(backend: Backend, message: String = "বই") =
        runBlocking { ChatStream(backend).events(ChatStreamRequest(newMessage = message)).toList() }

    private fun usageRows(backend: Backend) = runBlocking { backend.usageLog.recentForBreaker(1.hours).size }

    @Test
    fun aClientThatDisconnectsBeforeTheAiStepCostsNothing() {
        val job = Job()
        // The disconnect arrives while the free duplicate check runs, before the paid call.
        val transport = object : AnkiTransport by FakeTransport(mutableListOf("Default")) {
            override fun findNotes(query: String): List<Long> {
                job.cancel()
                return emptyList()
            }
        }
        val (backend, provider) = backend(transport, VALID_CARD)
        runBlocking {
            launch(Dispatchers.Default + job) { ChatStream(backend).events(ChatStreamRequest(newMessage = "বই")).toList() }.join()
        }
        assertEquals(0, provider.requests.size)
        assertEquals(0, usageRows(backend))
    }

    @Test
    fun malformedJsonIsRepairedWithExactlyOneMoreCall() {
        val (backend, provider) = backend(replies = arrayOf("{not json", VALID_CARD))
        val events = events(backend)
        assertEquals(2, provider.requests.size)
        assertEquals(2, usageRows(backend))
        assertEquals(listOf("usage", "usage", "card", "done"), events.map { it::class.simpleName!!.lowercase() })
    }

    @Test
    fun jsonThatStaysMalformedIsAnErrorAndNeverAThirdCall() {
        val (backend, provider) = backend(replies = arrayOf("{not json", "still {not json", VALID_CARD))
        val events = events(backend)
        assertEquals(2, provider.requests.size)
        assertEquals(2, usageRows(backend))
        assertEquals(ServerEvent.Error("Failed to parse AI response as JSON"), events[2])
        assertIs<ServerEvent.Done>(events.last())
    }

    @Test
    fun aValidReplyIsOneCall() {
        val (backend, provider) = backend(replies = arrayOf(VALID_CARD))
        events(backend)
        assertEquals(1, provider.requests.size)
    }
}
