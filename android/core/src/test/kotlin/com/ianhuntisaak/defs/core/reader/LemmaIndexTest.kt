package com.ianhuntisaak.defs.core.reader

import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.ai.MalformedLemmaReply
import com.ianhuntisaak.defs.core.ai.providers.CompletionReply
import com.ianhuntisaak.defs.core.cost.FakeClock
import com.ianhuntisaak.defs.core.cost.ScriptedProvider
import com.ianhuntisaak.defs.core.prompts.LemmaForm
import com.ianhuntisaak.defs.core.server.testBackend
import com.ianhuntisaak.defs.core.settings.SettingsPatch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.runTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNull
import kotlin.time.Duration.Companion.minutes

/**
 * The paid paths of the lemma index (`test_comprehensibility.py`'s index tests): what may call the
 * provider, how often, and what is stored. Real gateway and breaker, scripted provider.
 */
class LemmaIndexTest {
    private val clock = FakeClock()
    private var failing = false
    private var reply = """{"lemmas": {}, "names": []}"""
    private val provider = ScriptedProvider {
        if (failing) throw AiRequestException.Rejected(500, "down")
        CompletionReply(reply, ScriptedProvider.PRICED)
    }
    private val backend: Backend = testBackend(provider = provider).also {
        runBlocking { it.settings.save(SettingsPatch(openRouterApiKey = "sk-or-test")) }
    }
    private val limits = backend.shared.limits
    private val index = LemmaIndex(
        backend.lexicon, backend.ai, backend.prompts, backend.circuit, limits.aiBreaker, limits.lemmaIndex, clock,
    )
    private val bangla = backend.languages.forDeck("Bangla", runBlocking { backend.settings.settings() }.languageSettings)

    /** Distinct surfaces that need [calls] lemmatize calls when none is cached. */
    private fun words(calls: Int) = (1..(calls - 1) * limits.lemmaIndex.chunkSurfaces + 1).map { "w$it" }

    @Test
    fun `a deck build above the confirmation threshold makes no call until the user confirms it`() = runTest {
        val calls = limits.aiBreaker.confirmAboveCalls + 1
        val headwords = words(calls).toSet()

        index.buildDeckIndex("Bangla", headwords, bangla, IndexApproval(confirmed = false, retry = true))
        assertEquals(0, provider.requests.size)
        assertEquals(DeckIndexStatus(degraded = true, pendingCalls = calls), index.status("Bangla"))

        index.buildDeckIndex("Bangla", headwords, bangla, IndexApproval(confirmed = true, retry = false))
        assertEquals(calls, provider.requests.size)
        assertEquals(DeckIndexStatus(degraded = false, pendingCalls = 0), index.status("Bangla"))

        index.buildDeckIndex("Bangla", headwords, bangla, IndexApproval(confirmed = true, retry = false))
        assertEquals(calls, provider.requests.size, "every headword is cached now")
    }

    @Test
    fun `a failed build is not repeated within the backoff unless the user retries`() = runTest {
        val headwords = setOf("বাজারে")
        val automatic = IndexApproval(confirmed = false, retry = false)
        failing = true
        index.buildDeckIndex("Bangla", headwords, bangla, automatic)
        assertEquals(1, provider.requests.size)
        assertEquals(true, index.status("Bangla").degraded)

        clock.current += limits.lemmaIndex.failureBackoff - 1.minutes
        index.buildDeckIndex("Bangla", headwords, bangla, automatic)
        assertEquals(1, provider.requests.size, "no call within the backoff")

        failing = false
        index.buildDeckIndex("Bangla", headwords, bangla, IndexApproval(confirmed = false, retry = true))
        assertEquals(2, provider.requests.size)
        assertEquals(false, index.status("Bangla").degraded)
    }

    @Test
    fun `a passage needing more calls than one tap may make is refused before any call`() = runTest {
        val forms = words(limits.aiBreaker.confirmAboveCalls + 1).map { LemmaForm(it) }
        assertFailsWith<PassageTooLarge> { index.lemmatize(forms, bangla) }
        assertEquals(0, provider.requests.size)
    }

    @Test
    fun `a passage pays only for surfaces never lemmatized in its language`() = runTest {
        reply = """{"lemmas": {"বাজারে": "বাজার"}, "names": ["সুমন"]}"""
        val forms = listOf(LemmaForm("বাজারে", "বাজারে যাই"), LemmaForm("সুমন", "সুমন বলে"))
        val first = index.lemmatize(forms, bangla)
        assertEquals(mapOf("বাজারে" to "বাজার", "সুমন" to "সুমন"), first.lemmas)
        assertEquals(true, index.read(bangla).isName("সুমন"))

        val again = index.lemmatize(forms, bangla)
        assertEquals(first.lemmas, again.lemmas)
        assertNull(again.usage)
        assertEquals(1, provider.requests.size)
    }

    @Test
    fun `a reply that stays malformed after its one repair stores nothing`() = runTest {
        reply = "not json"
        assertFailsWith<MalformedLemmaReply> { index.lemmatize(listOf(LemmaForm("বাজারে")), bangla) }
        assertEquals(2, provider.requests.size, "the call and one repair")
        assertNull(index.read(bangla).lemma("বাজারে"))
    }
}
