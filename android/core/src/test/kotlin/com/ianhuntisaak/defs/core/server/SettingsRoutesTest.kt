package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.Backend
import io.ktor.client.request.put
import io.ktor.client.request.setBody
import io.ktor.client.statement.bodyAsText
import io.ktor.http.ContentType
import io.ktor.http.HttpStatusCode
import io.ktor.http.contentType
import io.ktor.server.testing.testApplication
import java.nio.file.Files
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

class SettingsRoutesTest {
    @Test
    fun savedKeyNeverReachesTheSettingsFileOrTheResponse() = testApplication {
        val key = "sk-or-v1-abcdefgh1234"
        val dataDir = Files.createTempDirectory("settings-route")
        application(buildServer(ServerDeps("android", { null }, testBackend(dataDir = dataDir), TEST_TOKEN, JobTracker.None)))
        val client = authorizedClient()

        val response = client.put("/api/settings") {
            contentType(ContentType.Application.Json)
            setBody("""{"openRouterApiKey": "$key", "leftHanded": true}""")
        }

        assertEquals(HttpStatusCode.OK, response.status)
        assertFalse(key in response.bodyAsText())
        val file = Files.readString(dataDir.resolve(Backend.SETTINGS_FILE))
        assertFalse(key in file, "the key was written to settings.json")
        assertTrue("leftHanded" in file, "other settings are still stored")
    }
}
