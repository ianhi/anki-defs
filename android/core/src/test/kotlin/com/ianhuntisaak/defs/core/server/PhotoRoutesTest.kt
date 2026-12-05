package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.ai.providers.CompletionReply
import com.ianhuntisaak.defs.core.cost.ScriptedProvider
import com.ianhuntisaak.defs.core.settings.SettingsPatch
import io.ktor.client.request.post
import io.ktor.client.request.setBody
import io.ktor.client.request.forms.MultiPartFormDataContent
import io.ktor.client.request.forms.formData
import io.ktor.client.statement.bodyAsText
import io.ktor.http.ContentType
import io.ktor.http.Headers
import io.ktor.http.HttpHeaders
import io.ktor.http.HttpStatusCode
import io.ktor.http.contentType
import io.ktor.server.testing.testApplication
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

private fun jpeg(seed: Int, size: Int = 4) = ByteArray(size) { if (it == 0) 0xFF.toByte() else if (it == 1) 0xD8.toByte() else if (it == 2) 0xFF.toByte() else seed.toByte() }

/** The money rules of the photo routes: a paid call only on a request that passed its checks, once. */
class PhotoRoutesTest {
    private fun deps(provider: ScriptedProvider) = testDeps(provider = provider).also {
        runBlocking { it.backend.settings.save(SettingsPatch(openRouterApiKey = "sk-or-test")) }
    }

    private fun photos(count: Int) = MultiPartFormDataContent(
        formData {
            repeat(count) { append("image", jpeg(it), Headers.build { append(HttpHeaders.ContentDisposition, "filename=\"p$it.jpg\"") }) }
            append("kind", "notes")
            append("language", "es-MX")
        },
    )

    @Test
    fun aPhotoOverTheSizeCapIsRefusedBeforeAnyCall() = testApplication {
        val provider = ScriptedProvider { error("unexpected paid call") }
        val deps = deps(provider)
        application(buildServer(deps))
        val over = (deps.backend.shared.limits.input.photoBytes + 1).toInt()

        val response = authorizedClient().post("/api/photo/extract") {
            setBody(MultiPartFormDataContent(formData { append("image", jpeg(1, over), Headers.build { append(HttpHeaders.ContentDisposition, "filename=\"big.jpg\"") }) }))
        }

        assertEquals(HttpStatusCode.BadRequest, response.status)
        assertTrue("photo is too large" in response.bodyAsText())
        assertEquals(0, provider.requests.size)
    }

    @Test
    fun aReadAboveTheConfirmThresholdMakesNoCallUntilConfirmedThenOneCallPerPage() = testApplication {
        val provider = ScriptedProvider { CompletionReply("Page text.", ScriptedProvider.PRICED) }
        val deps = deps(provider)
        application(buildServer(deps))
        val client = authorizedClient()
        val pages = deps.backend.shared.limits.aiBreaker.confirmAboveCalls + 1
        val created = client.post("/api/reader/texts") { setBody(photos(pages)) }.bodyAsText()
        val id = Json.parseToJsonElement(created).jsonObject.getValue("text").jsonObject.getValue("id").jsonPrimitive.content
        assertEquals(pages, Json.parseToJsonElement(created).jsonObject.getValue("text").jsonObject.getValue("pages").jsonArray.size)
        suspend fun read(body: String) = client.post("/api/reader/texts/$id/read") {
            contentType(ContentType.Application.Json)
            setBody(body)
        }

        assertEquals(HttpStatusCode.Conflict, read("{}").status)
        assertEquals(HttpStatusCode.Conflict, read("""{"confirmedCalls":${pages - 1}}""").status)
        assertEquals("""{"plannedCalls":$pages}""", read("""{"estimateOnly":true}""").bodyAsText())
        assertEquals(0, provider.requests.size)

        val confirmed = read("""{"confirmedCalls":$pages}""")

        assertEquals(HttpStatusCode.OK, confirmed.status)
        assertEquals(pages, "page_read".toRegex().findAll(confirmed.bodyAsText()).count())
        assertEquals(pages, provider.requests.size)
    }
}
