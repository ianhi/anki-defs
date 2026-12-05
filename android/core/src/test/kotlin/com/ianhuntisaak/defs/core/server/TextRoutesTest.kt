package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.Backend
import io.ktor.client.request.header
import io.ktor.client.request.put
import io.ktor.client.request.get
import io.ktor.client.request.setBody
import io.ktor.client.request.forms.MultiPartFormDataContent
import io.ktor.client.request.forms.formData
import io.ktor.client.request.request
import io.ktor.client.statement.bodyAsBytes
import io.ktor.client.statement.bodyAsText
import io.ktor.http.ContentType
import io.ktor.http.Headers
import io.ktor.http.HttpHeaders
import io.ktor.http.HttpMethod
import io.ktor.http.HttpStatusCode
import io.ktor.http.contentType
import io.ktor.server.testing.testApplication
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import java.nio.file.Files
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertTrue

private val WEBM = byteArrayOf(0x1A, 0x45, 0xDF.toByte(), 0xA3.toByte(), 1, 2, 3, 4, 5, 6)

class TextRoutesTest {
    @Test
    fun aRecordingIsServedInByteRangesSoAPlayerCanSeek() = testApplication {
        val deps = testDeps()
        application(buildServer(deps))
        val client = authorizedClient()

        val created = client.request("/api/reader/texts") {
            method = HttpMethod.Post
            contentType(ContentType.Application.Json)
            setBody("""{"kind":"notes","language":"es-MX","content":"Hola."}""")
        }.bodyAsText().let { Json.parseToJsonElement(it).jsonObject.getValue("text").jsonObject.getValue("id").jsonPrimitive.content }
        val upload = client.request("/api/reader/texts/$created/recordings") {
            method = HttpMethod.Post
            setBody(
                MultiPartFormDataContent(
                    formData {
                        append("kind", "self")
                        append("durationMs", "5")
                        append("audio", WEBM, Headers.build { append(HttpHeaders.ContentDisposition, "filename=\"a.webm\"") })
                    },
                ),
            )
        }
        val recordingId = Json.parseToJsonElement(upload.bodyAsText()).jsonObject.getValue("recording").jsonObject.getValue("id").jsonPrimitive.content

        val part = client.get("/api/reader/texts/$created/recordings/$recordingId") { header(HttpHeaders.Range, "bytes=4-7") }
        assertEquals(HttpStatusCode.PartialContent, part.status)
        assertEquals("bytes 4-7/10", part.headers[HttpHeaders.ContentRange])
        assertContentEquals(WEBM.copyOfRange(4, 8), part.bodyAsBytes())

        val past = client.get("/api/reader/texts/$created/recordings/$recordingId") { header(HttpHeaders.Range, "bytes=10-") }
        assertEquals(HttpStatusCode.RequestedRangeNotSatisfiable, past.status)

        val whole = client.get("/api/reader/texts/$created/recordings/$recordingId")
        assertEquals(HttpStatusCode.OK, whole.status)
        assertContentEquals(WEBM, whole.bodyAsBytes())
    }

    @Test
    fun startingTheBackendRemovesFilesNoRowNames() {
        val dataDir = Files.createTempDirectory("sweep")
        val orphan = dataDir.resolve(Backend.FILES_DIR).resolve("${"a".repeat(64)}.jpg")
        Files.createDirectories(orphan.parent)
        Files.write(orphan, byteArrayOf(1))
        testBackend(dataDir = dataDir).close()
        assertTrue(Files.notExists(orphan))
        dataDir.toFile().deleteRecursively()
    }

    @Test
    fun aNameIsKeptPerLanguageAndNormalized() = testApplication {
        val deps = testDeps()
        application(buildServer(deps))
        val client = authorizedClient()
        suspend fun mark(isName: Boolean) = client.put("/api/reader/names") {
            contentType(ContentType.Application.Json)
            setBody("""{"deck":"Spanish","surface":" MARÍA ","isName":$isName}""")
        }.status

        assertEquals(HttpStatusCode.OK, mark(true))
        val code = deps.backend.languages.forDeck("Spanish", deps.backend.settings.settings().languageSettings).code
        assertEquals(setOf("maría"), runBlocking { deps.backend.lexicon.names()[code] })
        assertEquals(HttpStatusCode.OK, mark(false))
        assertTrue(runBlocking { deps.backend.lexicon.names()[code].orEmpty() }.isEmpty())
    }
}
