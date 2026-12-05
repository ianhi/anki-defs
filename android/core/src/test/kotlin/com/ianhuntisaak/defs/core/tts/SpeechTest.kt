package com.ianhuntisaak.defs.core.tts

import com.ianhuntisaak.defs.core.ClientError
import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.anki.FakeTransport
import com.ianhuntisaak.defs.core.cost.AiCircuitTripped
import com.ianhuntisaak.defs.core.cost.Meter
import com.ianhuntisaak.defs.core.cost.ScriptedSpeech
import com.ianhuntisaak.defs.core.cost.realLimits
import com.ianhuntisaak.defs.core.server.testBackend
import com.ianhuntisaak.defs.core.settings.LanguageConfig
import com.ianhuntisaak.defs.core.settings.SettingsPatch
import com.ianhuntisaak.defs.core.settings.TtsSelection
import kotlinx.coroutines.test.runTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

/** The money rules of TTS: what one request costs, what stops a second call, what a trip prevents. Scripted speech, no network. */
class SpeechTest {
    private val speech = ScriptedSpeech()
    private val backend = testBackend(FakeTransport(), speech = speech)
    private val clips = backend.speech

    private suspend fun configure(
        provider: String = "openrouter",
        voices: List<String> = emptyList(),
        tts: Boolean = true,
        key: String = "sk-or-test",
        googleKey: String = "",
    ) {
        backend.settings.save(
            SettingsPatch(
                openRouterApiKey = key,
                ttsGoogleApiKey = googleKey,
                ttsEnabled = tts,
                languages = listOf(LanguageConfig(code = "bn-IN", chatDeck = "Bangla::Chat", tts = TtsSelection(provider, voices))),
            ),
        )
    }

    private suspend fun rows() = backend.usageLog.totals().lifetime

    @Test
    fun `one speak is one provider call and one usage row priced by characters`() = runTest {
        configure()
        val clip = clips.speak("বই", "bn-IN", null, null)
        assertEquals("clip", clip.audio.decodeToString())
        assertEquals(1, speech.requests.size)
        assertEquals(1, rows().requestCount)
        assertEquals(0, rows().unpricedCount)
        assertEquals(2 * 2e-5, rows().cost, 1e-12)
    }

    @Test
    fun `the same clip again is served from the cache`() = runTest {
        configure()
        clips.speak("বই", "bn-IN", null, null)
        clips.speak("**বই**", "bn-IN", "বই", null)
        assertEquals(1, speech.requests.size)
        assertEquals(1, rows().requestCount)
    }

    @Test
    fun `a failed synthesis is sent once, recorded as nothing, and not cached`() = runTest {
        val failing = ScriptedSpeech { throw AiRequestException.Rejected(500, "down") }
        val backend = testBackend(FakeTransport(), speech = failing)
        backend.settings.save(SettingsPatch(openRouterApiKey = "k", ttsEnabled = true, languages = listOf(LanguageConfig(code = "bn-IN", tts = TtsSelection("openrouter")))))
        assertFailsWith<AiRequestException> { backend.speech.speak("বই", "bn-IN", null, null) }
        assertEquals(1, failing.requests.size)
        assertEquals(0, backend.usageLog.totals().lifetime.requestCount)
        assertFailsWith<AiRequestException> { backend.speech.speak("বই", "bn-IN", null, null) }
        assertEquals(2, failing.requests.size) // a new tap is a new attempt; nothing retried by itself
    }

    @Test
    fun `a tripped tts breaker sends nothing and records nothing`() = runTest {
        configure()
        val limit = realLimits().ttsWindows.first().limit
        repeat(limit) { backend.circuit.recordAndCheck(Meter.Tts) }
        assertFailsWith<AiCircuitTripped> { clips.speak("বই", "bn-IN", null, null) }
        assertEquals(0, speech.requests.size)
        assertEquals(0, rows().requestCount)
    }

    @Test
    fun `text over the character cap is refused before any call`() = runTest {
        configure()
        val refusal = assertFailsWith<ClientError> { clips.speak("ক".repeat(backend.shared.limits.tts.maxSpeakChars + 1), "bn-IN", null, null) }
        assertEquals(400, refusal.status)
        assertEquals(0, speech.requests.size)
    }

    @Test
    fun `the character budget is counted in code points`() = runTest {
        configure()
        clips.speak("😀😀", "bn-IN", null, null)
        // Two code points, four UTF-16 units: the price is per code point.
        assertEquals(2 * 2e-5, rows().cost, 1e-12)
    }

    @Test
    fun `a provider without a price is recorded unpriced, never as free`() = runTest {
        configure(provider = "google", googleKey = "g-key")
        clips.speak("বই", "bn-IN", null, null)
        assertEquals(1, rows().unpricedCount)
        assertEquals(TtsProviderId.Google, speech.requests.single().provider)
    }

    @Test
    fun `a language with TTS off or no key makes no call`() = runTest {
        configure(tts = false)
        assertFailsWith<ClientError> { clips.speak("বই", "bn-IN", null, null) }
        configure(key = "")
        assertFailsWith<ClientError> { clips.speak("বই", "bn-IN", null, null) }
        assertEquals(0, speech.requests.size)
    }

    @Test
    fun `card audio names the stored file, skips what it cannot speak and never swallows a trip`() = runTest {
        configure()
        val settings = backend.settings.settings()
        val language = backend.languages.resolve("bn-IN", settings.languageSettings)
        val stored = mutableListOf<String>()
        val note = clips.forNote(settings, language, "bn-IN") { name, _ -> "renamed_$name".also { stored += it } }
        val ref = assertNotNullRef(note.clip("বই"))
        assertTrue(ref.startsWith("[sound:renamed_anki-defs-") && ref.endsWith(".mp3]"), ref)
        assertNull(note.clip("   "))
        assertNull(note.clip("ক".repeat(backend.shared.limits.tts.maxSpeakChars + 1)))
        assertEquals(1, speech.requests.size)
        // One clip is already counted; fill the window, so the next one trips it.
        repeat(realLimits().ttsWindows.first().limit - 1) { backend.circuit.recordAndCheck(Meter.Tts) }
        assertFailsWith<AiCircuitTripped> { note.clip("জল") }
        assertFalse(speech.requests.any { it.text == "জল" })
    }

    @Test
    fun `a note shares one voice across its fragments`() = runTest {
        configure(voices = listOf("george", "adam", "eve"))
        val settings = backend.settings.settings()
        val language = backend.languages.resolve("bn-IN", settings.languageSettings)
        val note = clips.forNote(settings, language, "bn-IN") { name, _ -> name }
        note.clip("বই")
        note.clip("আমার **বই** নতুন")
        assertEquals(1, speech.requests.map { it.voice }.distinct().size)
    }

    private fun assertNotNullRef(value: String?): String = value ?: error("expected a [sound:…] reference")
}
