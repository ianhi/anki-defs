package com.ianhuntisaak.defs.core.server

import com.ianhuntisaak.defs.core.ClientError
import io.ktor.client.request.get
import io.ktor.http.HttpStatusCode
import io.ktor.server.routing.get
import io.ktor.server.routing.routing
import io.ktor.server.testing.testApplication
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertIs

/** A server failure reaches the host's diagnostics; a refusal meant for the client does not. */
class FailureReportingTest {
    @Test
    fun anUnexpectedFailureIsReportedAndStillAnswers500() = testApplication {
        val reported = mutableListOf<Pair<String, Throwable>>()
        val deps = testDeps().let { ServerDeps(it.platform, it.assets, it.backend, it.apiToken, it.jobTracker, FailureListener { r, c -> reported += r to c }) }
        application {
            buildServer(deps)()
            routing {
                get("/api/test/boom") { error("boom") }
                get("/api/test/refused") { throw ClientError(400, "no") }
            }
        }
        val client = authorizedClient()
        assertEquals(HttpStatusCode.InternalServerError, client.get("/api/test/boom").status)
        assertEquals(HttpStatusCode.BadRequest, client.get("/api/test/refused").status)
        assertEquals(listOf("GET /api/test/boom"), reported.map { it.first })
        assertIs<IllegalStateException>(reported.single().second)
    }
}
