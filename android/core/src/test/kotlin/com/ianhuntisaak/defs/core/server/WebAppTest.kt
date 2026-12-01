package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.anki.AnkiEngine
import com.ianhuntisaak.defs.core.anki.FakeTransport
import com.ianhuntisaak.defs.core.shared.AssetSource
import com.ianhuntisaak.defs.core.shared.DirectoryAssetSource
import com.ianhuntisaak.defs.core.shared.RepoAssetSource
import io.ktor.client.request.get
import io.ktor.client.statement.bodyAsText
import io.ktor.http.HttpStatusCode
import io.ktor.server.routing.get
import io.ktor.server.routing.routing
import io.ktor.server.testing.ApplicationTestBuilder
import io.ktor.server.testing.testApplication
import java.io.File
import kotlin.io.path.createTempDirectory
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull
import kotlin.test.assertTrue

class WebAppTest {
    private val webDir: File = createTempDirectory("web").toFile().apply {
        resolve("index.html").writeText("<!doctype html><title>Defs</title>")
        resolve("assets").mkdirs()
        resolve("assets/app-abc123.js").writeText("console.log(1)")
    }
    private val assets: AssetSource = RepoAssetSource(File(System.getProperty("defs.sharedDir")), webDir)

    private fun app(block: suspend ApplicationTestBuilder.() -> Unit) = testApplication {
        application(buildServer(ServerDeps(platform = "android", assets = assets, anki = AnkiEngine(FakeTransport()))))
        block()
    }

    @Test
    fun healthAndPlatform() = app {
        assertEquals("""{"status":"ok"}""", client.get("/api/health").bodyAsText())
        assertEquals("""{"platform":"android"}""", client.get("/api/platform").bodyAsText())
    }

    @Test
    fun unknownApiRouteIsJson404() = app {
        val response = client.get("/api/nope")
        assertEquals(HttpStatusCode.NotFound, response.status)
        assertEquals("""{"error":"Not Found"}""", response.bodyAsText())
    }

    @Test
    fun spaServesIndexForAppPathsAndFilesAsIs() = app {
        assertTrue("<title>Defs</title>" in client.get("/").bodyAsText())
        assertTrue("<title>Defs</title>" in client.get("/reader/texts/3").bodyAsText())
        val js = client.get("/assets/app-abc123.js")
        assertEquals("console.log(1)", js.bodyAsText())
        assertEquals("public, max-age=31536000, immutable", js.headers["Cache-Control"])
        assertEquals(HttpStatusCode.NotFound, client.get("/missing.png").status)
    }

    @Test
    fun spaNeverServesFilesOutsideTheWebDir() = app {
        // An extensionless path falls back to the client's index page, never the file.
        val body = client.get("/..%2F..%2F..%2Fetc%2Fpasswd").bodyAsText()
        assertTrue("<title>Defs</title>" in body)
        assertEquals(HttpStatusCode.NotFound, client.get("/..%2F..%2Fetc%2Fhost.conf").status)
    }

    @Test
    fun directorySourceRefusesTraversal() {
        val source = DirectoryAssetSource(webDir.resolve("assets"))
        assertNull(source.read("../index.html"))
        assertEquals("console.log(1)", source.read("app-abc123.js")?.decodeToString())
    }

    @Test
    fun clientErrorBecomesItsStatus() = testApplication {
        application(buildServer(ServerDeps("android", assets, AnkiEngine(FakeTransport()))))
        application { routing { get("/api/teapot") { throw ClientError(418, "short and stout") } } }
        val response = client.get("/api/teapot")
        assertEquals(418, response.status.value)
        assertEquals("""{"error":"short and stout"}""", response.bodyAsText())
    }
}
