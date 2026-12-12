package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.settings.InMemorySecretStore
import com.ianhuntisaak.defs.core.settings.SecretField
import io.ktor.client.request.HttpRequestBuilder
import io.ktor.client.request.get
import io.ktor.client.request.header
import io.ktor.client.request.options
import io.ktor.client.statement.HttpResponse
import io.ktor.client.statement.bodyAsText
import io.ktor.http.HttpHeaders
import io.ktor.http.HttpStatusCode
import io.ktor.server.testing.ApplicationTestBuilder
import io.ktor.server.testing.testApplication
import io.ktor.server.cio.CIO
import io.ktor.server.engine.embeddedServer
import kotlinx.coroutines.runBlocking
import java.net.Socket
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue
import kotlin.test.assertFalse
import kotlin.test.assertNotEquals
import kotlin.test.assertNull

/** Loopback is not trusted on a phone: what reaches `/api` without the token must be refused. */
class RequestGuardTest {
    private val token = TEST_TOKEN.value

    private fun guarded(block: suspend ApplicationTestBuilder.() -> Unit) = testApplication {
        application(buildServer(testDeps(assets = { path -> "<html>".encodeToByteArray().takeIf { path == "web/index.html" } })))
        block()
    }

    private suspend fun ApplicationTestBuilder.api(configure: HttpRequestBuilder.() -> Unit = {}): HttpResponse =
        loopbackClient().get("/api/settings", configure)

    @Test
    fun noTokenIsRefusedAsJson() = guarded {
        val response = api()
        assertEquals(HttpStatusCode.Unauthorized, response.status)
        assertEquals("""{"error":"Invalid or missing API token"}""", response.bodyAsText())
    }

    @Test
    fun bearerAndCookieAreAccepted() = guarded {
        assertEquals(HttpStatusCode.OK, api { header(HttpHeaders.Authorization, "Bearer $token") }.status)
        assertEquals(HttpStatusCode.OK, api { header(HttpHeaders.Cookie, "${ApiToken.COOKIE_NAME}=$token") }.status)
    }

    @Test
    fun wrongOrNearMissTokensAreRefused() = guarded {
        assertEquals(HttpStatusCode.Unauthorized, api { header(HttpHeaders.Cookie, "${ApiToken.COOKIE_NAME}=wrong") }.status)
        assertEquals(HttpStatusCode.Unauthorized, api { header(HttpHeaders.Authorization, "Bearer ${token.dropLast(1)}") }.status)
        assertEquals(HttpStatusCode.Unauthorized, api { header(HttpHeaders.Authorization, "Basic $token") }.status)
    }

    @Test
    fun everyApiRouteNeedsTheTokenIncludingHealth() = guarded {
        assertEquals(HttpStatusCode.Unauthorized, loopbackClient().get("/api/health").status)
        assertEquals(HttpStatusCode.Unauthorized, loopbackClient().get("/api/nope").status)
    }

    @Test
    fun theSpaLoadsWithoutAToken() = guarded {
        assertEquals(HttpStatusCode.OK, loopbackClient().get("/").status)
    }

    @Test
    fun aForeignHostOrOriginOrSiteIsRefusedEvenWithTheToken() = guarded {
        val bearer: HttpRequestBuilder.() -> Unit = { header(HttpHeaders.Authorization, "Bearer $token") }
        assertEquals(HttpStatusCode.Forbidden, api { bearer(); headers[HttpHeaders.Host] = "evil.example" }.status)
        assertEquals(HttpStatusCode.Forbidden, api { bearer(); header(HttpHeaders.Origin, "http://evil.example") }.status)
        assertEquals(HttpStatusCode.Forbidden, api { bearer(); header("Sec-Fetch-Site", "cross-site") }.status)
    }

    @Test
    fun corsEchoesOnlyAnAllowedOrigin() = guarded {
        val allowed = api { header(HttpHeaders.Origin, "http://127.0.0.1:28737") }
        assertEquals("http://127.0.0.1:28737", allowed.headers[HttpHeaders.AccessControlAllowOrigin])
        assertNull(api().headers[HttpHeaders.AccessControlAllowOrigin])
        assertNull(api { header(HttpHeaders.Origin, "http://evil.example") }.headers[HttpHeaders.AccessControlAllowOrigin])
    }

    @Test
    fun preflightNeedsNoTokenButStillChecksHostAndOrigin() = guarded {
        val ok = loopbackClient().options("/api/settings") { header(HttpHeaders.Origin, "http://localhost:5173") }
        assertEquals(HttpStatusCode.OK, ok.status)
        assertNotEquals(null, ok.headers[HttpHeaders.AccessControlAllowMethods])
        val foreign = loopbackClient().options("/api/settings") { header(HttpHeaders.Origin, "http://evil.example") }
        assertEquals(HttpStatusCode.Forbidden, foreign.status)
    }

    @Test
    fun theTokenIsCreatedOnceAndKept() {
        val secrets = InMemorySecretStore()
        val first = ApiToken.loadOrCreate(secrets)
        assertEquals(first, ApiToken.loadOrCreate(secrets))
        assertEquals(first.value, secrets.values[SecretField.ApiToken])
        assertEquals(43, first.value.length, "32 bytes as unpadded URL-safe base64")
        assertFalse(first.value in first.toString())
    }

    @Test
    fun anEncodedOrOddApiPathNeverReachesARouteWithoutTheToken() = guarded {
        // The router decodes path segments; the guard must not be skipped by an encoding of "/api".
        listOf("/%61pi/settings", "/api%2Fsettings", "/api/./settings", "/api/../api/settings", "/api//settings", "/API/settings", "/api/settings/", "/%2Fapi/settings").forEach { path ->
            val response = loopbackClient().get(path)
            assertTrue(
                response.status == HttpStatusCode.Unauthorized || response.status == HttpStatusCode.NotFound ||
                    response.bodyAsText() == "<html>",
                "$path answered ${response.status}: ${response.bodyAsText().take(80)}",
            )
        }
    }

    @Test
    fun aDoubledSlashBeforeApiNeverReachesARouteWithoutTheToken() {
        // An HTTP client reads a leading "//" as an authority, so the request line is written by hand
        // to the real CIO engine the app runs.
        val server = embeddedServer(CIO, host = "127.0.0.1", port = 0, module = buildServer(testDeps(assets = { null }))).start(wait = false)
        try {
            val port = runBlocking { server.engine.resolvedConnectors().first().port }
            listOf("//api/settings", "///api/settings", "/./api/settings").forEach { target ->
                val status = Socket("127.0.0.1", port).use { socket ->
                    socket.getOutputStream().write("GET $target HTTP/1.1\r\nHost: 127.0.0.1:$port\r\nConnection: close\r\n\r\n".toByteArray())
                    socket.getInputStream().bufferedReader().readLine()
                }
                assertTrue(status.split(" ").getOrNull(1) in setOf("400", "401", "404"), "$target answered $status")
            }
        } finally {
            server.stop(0, 0)
        }
    }
}
