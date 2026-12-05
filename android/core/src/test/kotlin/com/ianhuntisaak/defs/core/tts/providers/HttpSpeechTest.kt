package com.ianhuntisaak.defs.core.tts.providers

import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.cost.ApiKey
import com.ianhuntisaak.defs.core.settings.TtsVoiceCatalog
import com.ianhuntisaak.defs.core.tts.SpeechRequest
import com.ianhuntisaak.defs.core.tts.TtsProviderId
import com.ianhuntisaak.defs.core.tts.GoogleVoice
import com.ianhuntisaak.defs.core.tts.toSpeechVoice
import com.sun.net.httpserver.HttpServer
import kotlinx.coroutines.test.runTest
import java.io.File
import java.net.InetSocketAddress
import java.util.Base64
import java.util.concurrent.CopyOnWriteArrayList
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertContains
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith

/** The real speech transport against a local server: what it sends, and that it sends only once. No network. */
class HttpSpeechTest {
    private class Seen(val path: String, val query: String?, val authorization: String?, val body: String)

    private val seen = CopyOnWriteArrayList<Seen>()
    private var status = 200
    private var answer: ByteArray = ByteArray(0)
    private val server = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0).apply {
        createContext("/") { exchange ->
            seen += Seen(exchange.requestURI.path, exchange.requestURI.query, exchange.requestHeaders.getFirst("Authorization"), exchange.requestBody.readBytes().decodeToString())
            exchange.sendResponseHeaders(status, answer.size.toLong())
            exchange.responseBody.use { it.write(answer) }
        }
        start()
    }
    private val base = "http://127.0.0.1:${server.address.port}"
    private val transport = HttpSpeech(openRouterBase = base, googleBase = base)
    private val model = TtsVoiceCatalog.parse(File(System.getProperty("defs.sharedDir"), "data/tts-models.json").readText()).models.first()

    @AfterTest
    fun stop() = server.stop(0)

    @Test
    fun `an OpenRouter clip is one signed request naming the model and a voice the model offers`() = runTest {
        answer = "MP3".encodeToByteArray()
        val audio = transport.synthesize(SpeechRequest(TtsProviderId.OpenRouter, "বই", "bn-IN", "not-a-voice", model), ApiKey("sk-test"))
        assertEquals("MP3", audio.decodeToString())
        val sent = seen.single()
        assertEquals("/audio/speech", sent.path)
        assertEquals("Bearer sk-test", sent.authorization)
        assertContains(sent.body, "\"model\":\"${model.id}\"")
        assertContains(sent.body, "\"voice\":\"${model.defaultVoice}\"")
        assertContains(sent.body, "\"response_format\":\"mp3\"")
    }

    @Test
    fun `a failing answer is sent once and surfaces the provider's message`() = runTest {
        status = 500
        answer = """{"error":{"message":"overloaded"}}""".encodeToByteArray()
        val failure = assertFailsWith<AiRequestException.Rejected> {
            transport.synthesize(SpeechRequest(TtsProviderId.OpenRouter, "x", "bn-IN", null, model), ApiKey("k"))
        }
        assertEquals("overloaded", failure.detail)
        assertEquals(1, seen.size)
    }

    @Test
    fun `an empty OpenRouter body is not audio`() = runTest {
        assertFailsWith<IllegalArgumentException> {
            transport.synthesize(SpeechRequest(TtsProviderId.OpenRouter, "x", "bn-IN", null, model), ApiKey("k"))
        }
    }

    @Test
    fun `a Google clip decodes the base64 audio and carries the key and voice`() = runTest {
        answer = """{"audioContent":"${Base64.getEncoder().encodeToString("MP3".encodeToByteArray())}"}""".encodeToByteArray()
        val audio = transport.synthesize(SpeechRequest(TtsProviderId.Google, "বই", "bn-IN", "bn-IN-Wavenet-A", null), ApiKey("g-key"))
        assertEquals("MP3", audio.decodeToString())
        val sent = seen.single()
        assertEquals("/text:synthesize", sent.path)
        assertEquals("key=g-key", sent.query)
        assertContains(sent.body, "\"name\":\"bn-IN-Wavenet-A\"")
    }

    @Test
    fun `Google voices are listed by locale and named by tier`() = runTest {
        answer = """{"voices":[{"name":"bn-IN-Chirp3-HD-Kore","ssmlGender":"FEMALE"},{"name":"bn-IN-Standard-A","ssmlGender":"SSML_VOICE_GENDER_UNSPECIFIED"},{"ssmlGender":"MALE"}]}""".encodeToByteArray()
        val voices = transport.googleVoices(ApiKey("g-key"), "bn-IN")
        assertEquals("key=g-key&languageCode=bn-IN", seen.single().query)
        assertEquals(listOf("Chirp3 HD" to "female", "Standard" to null), voices.map { it.toSpeechVoice() }.map { it.category to it.gender })
        assertEquals("Kore", GoogleVoice("bn-IN-Chirp3-HD-Kore", null).toSpeechVoice().displayName)
    }
}
