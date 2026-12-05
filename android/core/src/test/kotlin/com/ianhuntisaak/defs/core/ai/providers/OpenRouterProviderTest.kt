package com.ianhuntisaak.defs.core.ai.providers

import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.cost.ApiKey
import com.ianhuntisaak.defs.core.cost.sharedLimits
import com.ianhuntisaak.defs.core.shared.PricePerMillion
import com.sun.net.httpserver.HttpServer
import kotlinx.coroutines.test.runTest
import java.net.InetSocketAddress
import java.util.concurrent.CopyOnWriteArrayList
import kotlin.test.AfterTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse

/** The real provider against a local server: what it sends, and that it sends only once. No network. */
class OpenRouterProviderTest {
    private class Seen(val path: String, val authorization: String?, val body: String)

    private val seen = CopyOnWriteArrayList<Seen>()
    private var status = 200
    private var answer = "{}"
    private val server = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0).apply {
        createContext("/") { exchange ->
            seen += Seen(exchange.requestURI.path, exchange.requestHeaders.getFirst("Authorization"), exchange.requestBody.readBytes().decodeToString())
            val bytes = answer.encodeToByteArray()
            exchange.sendResponseHeaders(status, bytes.size.toLong())
            exchange.responseBody.use { it.write(bytes) }
        }
        start()
    }
    private val provider = OpenRouterProvider(sharedLimits().ai, "http://127.0.0.1:${server.address.port}")
    private val request = CompletionRequest("m/x", "system", "user", 100, jsonMode = false, image = null, reasoning = null)

    @AfterTest
    fun stop() = server.stop(0)

    @Test
    fun `a completion is one signed request and its reply is parsed`() = runTest {
        answer = """{"choices":[{"message":{"content":"hi"}}],"usage":{"prompt_tokens":3,"completion_tokens":1,"cost":0.5}}"""
        val reply = provider.complete(request, ApiKey("sk-test"))
        assertEquals("hi", reply.text)
        assertEquals(0.5, reply.usage?.cost)
        val sent = seen.single()
        assertEquals("/chat/completions", sent.path)
        assertEquals("Bearer sk-test", sent.authorization)
    }

    @Test
    fun `an error status is reported with the provider's message and never retried`() = runTest {
        status = 429
        answer = """{"error":{"message":"slow down"}}"""
        val failure = assertFailsWith<AiRequestException.Rejected> { provider.complete(request, ApiKey("sk-test")) }
        assertEquals(429, failure.status)
        assertEquals("slow down", failure.detail)
        assertEquals(1, seen.size)
        assertFalse("sk-test" in failure.toString())
    }

    @Test
    fun `a redirect is not followed`() = runTest {
        status = 302
        assertFailsWith<AiRequestException.Rejected> { provider.complete(request, ApiKey("k")) }
        assertEquals(1, seen.size)
    }

    @Test
    fun `list prices are read per million tokens and unusable entries skipped`() = runTest {
        answer = """{"data":[
            {"id":"a/b","pricing":{"prompt":"0.0000003","completion":"0.0000025"}},
            {"id":"router","pricing":{"prompt":"-1","completion":"-1"}},
            {"id":"no-price"}]}"""
        assertEquals(mapOf("a/b" to PricePerMillion(0.3, 2.5)), provider.modelPrices())
        assertEquals(null, seen.single().authorization)
    }
}
