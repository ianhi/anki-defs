package com.ianhuntisaak.defs.core.scenarios

import com.ianhuntisaak.defs.core.cost.AiCircuitTripped
import com.ianhuntisaak.defs.core.cost.CallSpec
import com.ianhuntisaak.defs.core.cost.Capability
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertTrue

/** The harness itself: the matchers, the format checks, route skipping and the fake world. */
class HarnessTest {
    private fun expected(json: String) = Expected.parse(Json.parseToJsonElement(json))
    private fun json(text: String): JsonElement = Json.parseToJsonElement(text)
    private fun diffs(expected: String, actual: String, subset: Boolean = false) =
        mismatches(expected(expected), json(actual), "x", subset)

    @Test
    fun anyMatchesByKind() {
        assertTrue(diffs("""{"a": {"${'$'}any": "number"}}""", """{"a": 1.5}""").isEmpty())
        assertTrue(diffs("""{"a": {"${'$'}any": "number"}}""", """{"a": true}""").isNotEmpty())
        assertTrue(diffs("""{"a": {"${'$'}any": "string"}}""", """{"a": "s"}""").isEmpty())
        assertTrue(diffs("""{"a": {"${'$'}any": "id"}}""", """{"a": 0}""").isEmpty())
        assertTrue(diffs("""{"a": {"${'$'}any": "id"}}""", """{"a": ""}""").isNotEmpty())
        assertTrue(diffs("""{"a": {"${'$'}any": "id"}}""", """{"a": 1.5}""").isNotEmpty())
    }

    @Test
    fun ignoreMatchesAnyTypeButTheKeyMustExist() {
        assertTrue(diffs("""{"a": {"${'$'}ignore": true}}""", """{"a": [1]}""").isEmpty())
        assertTrue(diffs("""{"a": {"${'$'}ignore": true}}""", """{"a": null}""").isEmpty())
        assertTrue(diffs("""{"a": {"${'$'}ignore": true}}""", """{"b": 1}""", subset = true).isNotEmpty())
    }

    @Test
    fun objectsAreExactUnlessSubset() {
        assertTrue(diffs("""{"a": 1}""", """{"a": 1, "b": 2}""").isNotEmpty())
        assertTrue(diffs("""{"a": 1}""", """{"a": 1, "b": 2}""", subset = true).isEmpty())
        assertTrue(diffs("""{"a": {"b": 1}}""", """{"a": {"b": 1, "c": 2}}""", subset = true).isEmpty())
        assertTrue(diffs("""{"a": 1, "b": 2}""", """{"a": 1}""", subset = true).isNotEmpty())
    }

    @Test
    fun listsCompareByPositionAndLengthEvenInASubset() {
        assertTrue(diffs("[1, 2]", "[2, 1]").isNotEmpty())
        assertTrue(diffs("[1, 2]", "[1, 2, 3]", subset = true).isNotEmpty())
        assertTrue(diffs("""[{"a": 1}]""", """[{"a": 1, "b": 2}]""", subset = true).isEmpty())
    }

    @Test
    fun scalarsCompareLikeFixtures() {
        assertTrue(diffs("1", "1.0").isEmpty())
        assertTrue(diffs("true", "1").isNotEmpty())
        assertTrue(diffs("null", "null").isEmpty())
    }

    @Test
    fun anUnknownDollarObjectIsAFormatError() {
        assertFailsWith<ScenarioFormatError> { expected("""{"${'$'}anything": "string"}""") }
        assertFailsWith<ScenarioFormatError> { expected("""{"${'$'}any": "bool"}""") }
        assertFailsWith<ScenarioFormatError> { expected("""{"${'$'}ignore": false}""") }
    }

    @Test
    fun anUnknownScenarioKeyIsRefused() {
        val text = """{"name": "typo", "description": "x", "steps": [{"name": "s",
            "request": {"method": "GET", "path": "/api/health"},
            "expect": {"status": 200, "body": {}, "expectBody": {}}}]}"""
        assertTrue(assertFailsWith<ScenarioFormatError> { ScenarioFiles.parse(text, "typo") }.message.orEmpty().contains("expectBody"))
    }

    @Test
    fun aStepNeedsExactlyOneKindOfBody() {
        val text = """{"name": "n", "description": "x", "steps": [{"name": "s",
            "request": {"method": "GET", "path": "/api/health"}, "expect": {"status": 200}}]}"""
        assertFailsWith<ScenarioFormatError> { ScenarioFiles.parse(text, "n") }
    }

    @Test
    fun theNameMustEqualTheFileName() {
        val text = """{"name": "other", "description": "x", "steps": [{"name": "s",
            "request": {"method": "GET", "path": "/api/health"}, "expect": {"status": 200, "body": {}}}]}"""
        assertFailsWith<ScenarioFormatError> { ScenarioFiles.parse(text, "n") }
    }

    @Test
    fun theEventStreamDropsHeartbeatsAndKeepsOrder() {
        val body = ": ping\n\ndata: {\"type\": \"a\", \"data\": 1}\n\n: ping\n\ndata: {\"type\": \"done\", \"data\": null}\n\n"
        assertEquals(
            listOf(json("""{"type": "a", "data": 1}"""), json("""{"type": "done", "data": null}""")),
            parseEventStream(body),
        )
    }

    @Test
    fun aRouteMatchesItsPatternByMethodAndSegments() {
        val pending = PendingRoutes.of(listOf("DELETE /api/anki/notes/:id", "POST /api/chat/stream"))
        fun touched(method: Method, path: String) =
            pending.touchedBy(scenarioOf(ScenarioRequest(method, path)))

        assertEquals(listOf("DELETE /api/anki/notes/:id"), touched(Method.DELETE, "/api/anki/notes/500"))
        assertEquals(listOf("POST /api/chat/stream"), touched(Method.POST, "/api/chat/stream?x=1"))
        assertTrue(touched(Method.GET, "/api/anki/notes/500").isEmpty())
        assertTrue(touched(Method.DELETE, "/api/anki/notes").isEmpty())
    }

    @Test
    fun aScenarioOnPortedRoutesRunsThroughTheApp() {
        val text = """{"name": "health", "description": "x", "steps": [
            {"name": "health", "request": {"method": "GET", "path": "/api/health"},
             "expect": {"status": 200, "body": {"status": "ok"}}},
            {"name": "unknown", "request": {"method": "GET", "path": "/api/nope"},
             "expect": {"status": 404, "body": {"error": {"${'$'}any": "string"}}}}]}"""
        assertEquals(emptyList(), runScenario(ScenarioFiles.parse(text, "health")))
    }

    @Test
    fun aWrongExpectationIsReported() {
        val text = """{"name": "wrong", "description": "x", "steps": [
            {"name": "health", "request": {"method": "GET", "path": "/api/health"},
             "expect": {"status": 201, "bodySubset": {"status": "bad"}, "bodyAbsent": ["status"]}}]}"""
        assertEquals(3, runScenario(ScenarioFiles.parse(text, "wrong")).size)
    }

    @Test
    fun theWorldWiresGatewayUsageAndBreakerToTheScript() = runBlocking {
        val text = """{"name": "world", "description": "x", "settings": {"openRouterApiKey": "sk-or-v1-scenario0000"}, "breaker": {"trip": "short"},
            "ai": [{"text": "hi", "usage": {"inputTokens": 3, "outputTokens": 4, "provider": "p", "model": "m", "cost": 0.5}}],
            "steps": [{"name": "s", "request": {"method": "GET", "path": "/api/health"},
                       "expect": {"status": 200, "body": {"status": "ok"}}}]}"""
        ScenarioWorld.create(ScenarioFiles.parse(text, "world")).use { world ->
            world.prepare()
            // The breaker is open: the call is refused before the provider is touched.
            assertFailsWith<AiCircuitTripped> { world.gateway.call(CallSpec(Capability.Text, "sys", "usr")) }
            assertTrue(world.aiRequests().isEmpty())
            world.circuit.reset()

            assertEquals("hi", world.gateway.call(CallSpec(Capability.Json, "sys", "usr")).text)
            assertEquals(listOf(ProviderCall("json", "sys", "usr")), world.aiRequests())
            val row = world.usageRows().single()
            assertEquals("""{"meter":"ai","provider":"p","model":"m","inputTokens":3,"cachedInputTokens":0,"outputTokens":4,"cost":0.5,"priced":true}""", row.toString())
        }
    }

    @Test
    fun capturedValuesFillLaterStepsAndExpectations() {
        val variables = Variables()
        assertEquals("p1", json("""{"text": {"pages": [{"id": "p1"}]}}""").captureAt("text.pages.0.id"))
        assertEquals("7", json("""{"a": 7}""").captureAt("a"))
        assertEquals(null, json("""{"a": [1]}""").captureAt("a.3"))
        assertEquals(null, json("""{"a": true}""").captureAt("a"))
        variables["id"] = "abc"
        assertEquals(json("""{"p": "/x/abc", "n": [1, "abc"]}"""), variables.fill(json("""{"p": "/x/{{id}}", "n": [1, "{{id}}"]}""")))
        assertTrue(mismatches(variables.fill(expected("""{"id": "{{id}}"}""")), json("""{"id": "abc"}"""), "x").isEmpty())
        assertFailsWith<UnknownVariable> { variables.fill("{{missing}}") }
    }

    @Test
    fun aFileExpectationNeedsItsContentTypeAndBytes() {
        val text = """{"name": "n", "description": "x", "steps": [{"name": "s",
            "request": {"method": "PATCH", "path": "/api/x"}, "expect": {"status": 200, "bodyBase64": "AA=="}}]}"""
        assertFailsWith<ScenarioFormatError> { ScenarioFiles.parse(text, "n") }
    }

    private fun scenarioOf(request: ScenarioRequest) = Scenario(
        name = "n",
        description = "d",
        steps = listOf(Step("s", request, StepExpectation(Expected.Scalar(kotlinx.serialization.json.JsonPrimitive(200)), body = Expected.Fields(emptyMap())))),
    )
}
