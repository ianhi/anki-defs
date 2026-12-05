package com.ianhuntisaak.defs.core.reader

import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.ai.providers.CompletionReply
import com.ianhuntisaak.defs.core.cost.ScriptedProvider
import com.ianhuntisaak.defs.core.db.FileType
import com.ianhuntisaak.defs.core.db.NewPage
import com.ianhuntisaak.defs.core.db.NewText
import com.ianhuntisaak.defs.core.db.Upload
import com.ianhuntisaak.defs.core.server.ServerEvent
import com.ianhuntisaak.defs.core.server.testBackend
import com.ianhuntisaak.defs.core.settings.SettingsPatch
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.async
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.yield
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertIs

/** The money rules of the read job: one call per unread photo page, never a page twice. */
class PageReadingTest {
    private fun photo(seed: Int) = Upload(byteArrayOf(0xFF.toByte(), 0xD8.toByte(), 0xFF.toByte(), seed.toByte()), FileType.Jpeg)

    private fun reading(backend: Backend) = PageReading(
        backend.texts, backend.ai, backend.prompts, backend.circuit, backend.shared.limits.reader.suggestedTitleChars,
    )

    private suspend fun jobOf(backend: Backend, pageCount: Int): ReadJob {
        backend.settings.save(SettingsPatch(openRouterApiKey = "sk-or-test"))
        val text = backend.texts.createText(
            NewText("es-MX", "t", TextKind.Notes),
            List(pageCount) { NewPage(null, PageOrigin.Photo, photo(it)) },
        )
        return ReadJob(text.head.id, backend.languages.knownOrPrimary("es-MX", backend.settings.settings().languageSettings), backend.texts.unreadImagePages(text.head.id))
    }

    @Test
    fun aReadMakesExactlyOneCallPerUnreadPageAndFillsEachOne() = runBlocking {
        val provider = ScriptedProvider { CompletionReply("Page text.", ScriptedProvider.PRICED) }
        val backend = testBackend(provider = provider)
        val job = jobOf(backend, 3)

        val events = reading(backend).events(job).toList()

        assertEquals(3, provider.requests.size)
        assertEquals(3, backend.circuit.status().plan.used)
        assertEquals(3, events.count { it is ServerEvent.PageRead })
        assertIs<ServerEvent.Done>(events.last())
        assertEquals(emptyList(), backend.texts.unreadImagePages(job.textId))
    }

    @Test
    fun aPageAnotherJobIsReadingIsSkippedAndNotPaidForTwice() = runBlocking {
        val gate = CompletableDeferred<Unit>()
        val provider = ScriptedProvider {
            gate.await()
            CompletionReply("Page text.", ScriptedProvider.PRICED)
        }
        val backend = testBackend(provider = provider)
        val job = jobOf(backend, 1)
        val reader = reading(backend)

        val first = async { reader.events(job).toList() }
        while (provider.requests.isEmpty()) yield()
        val second = reader.events(job).toList()
        gate.complete(Unit)
        val firstEvents = first.await()

        assertEquals(listOf(ServerEvent.Done()), second)
        assertEquals(1, provider.requests.size)
        assertEquals(1, firstEvents.count { it is ServerEvent.PageRead })
    }

    @Test
    fun aPageIsFreeToReadAgainOnceTheJobThatClaimedItEnded() = runBlocking {
        val provider = ScriptedProvider { CompletionReply("", ScriptedProvider.PRICED) }
        val backend = testBackend(provider = provider)
        val job = jobOf(backend, 1)
        val reader = reading(backend)

        reader.events(job).toList()
        reader.events(job).toList()

        // A photo with no text stays unread, so the second tap reads it again: one call per tap.
        assertEquals(2, provider.requests.size)
    }
}
