package com.ianhuntisaak.defs.core.scenarios

import com.ianhuntisaak.defs.core.server.authorizedClient
import com.ianhuntisaak.defs.core.server.buildServer
import io.ktor.client.HttpClient
import io.ktor.client.request.forms.MultiPartFormDataContent
import io.ktor.client.request.forms.formData
import io.ktor.client.request.request
import io.ktor.client.request.setBody
import io.ktor.client.statement.HttpResponse
import io.ktor.client.statement.bodyAsText
import io.ktor.http.ContentType
import io.ktor.http.Headers
import io.ktor.http.HttpHeaders
import io.ktor.http.HttpMethod
import io.ktor.http.contentType
import io.ktor.server.testing.testApplication
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import java.util.Base64

/**
 * Runs [scenario] against the whole app in a fresh [ScenarioWorld] and returns every difference
 * from what it expects (empty when it passes). Matches `test_route_scenarios.run_scenario`.
 */
fun runScenario(scenario: Scenario): List<String> {
    val diffs = mutableListOf<String>()
    testApplication {
        ScenarioWorld.create(scenario).use { world ->
            world.prepare()
            application(buildServer(world.serverDeps()))
            val client = authorizedClient()
            scenario.steps.forEach { diffs += runStep(client, it) }
            diffs += mismatches(
                Expected.Items(scenario.expectAiRequests.map { it.asExpected() }),
                JsonArray(world.aiRequests().map { it.asJson() }),
                "AI requests",
            )
            diffs += mismatches(
                Expected.Items(scenario.expectUsage.map { it.asExpected() }),
                JsonArray(world.usageRows()),
                "usage rows",
            )
        }
    }
    return diffs
}

private suspend fun runStep(client: HttpClient, step: Step): List<String> {
    val response = client.request(step.request.path) {
        method = HttpMethod.parse(step.request.method.name)
        step.request.json?.let {
            contentType(ContentType.Application.Json)
            setBody(it.toString())
        }
        step.request.multipart?.let { setBody(MultiPartFormDataContent(it.toFormData())) }
    }
    val statusDiffs = mismatches(step.expect.status, JsonPrimitive(response.status.value), "${step.name}: status")
    return statusDiffs + when (val expected = step.expect.response) {
        is ExpectedResponse.Json -> jsonDiffs(step, expected, response)
        is ExpectedResponse.EventStream -> streamDiffs(step, expected, response)
    }
}

private suspend fun jsonDiffs(step: Step, expected: ExpectedResponse.Json, response: HttpResponse): List<String> {
    val type = response.contentType()
    if (type?.match(ContentType.Application.Json) != true) {
        return listOf("${step.name}: expected JSON, got $type: ${response.bodyAsText().take(200)}")
    }
    val body = Json.parseToJsonElement(response.bodyAsText())
    val absent = step.expect.bodyAbsent.filter { body is JsonObject && it in body }
        .map { "${step.name}: body has '$it', which must be absent" }
    return mismatches(expected.body, body, "${step.name}: body", expected.subset) + absent
}

private suspend fun streamDiffs(step: Step, expected: ExpectedResponse.EventStream, response: HttpResponse): List<String> {
    val type = response.contentType()
    if (type?.match(ContentType.Text.EventStream) != true) return listOf("${step.name}: expected an SSE response, got $type")
    val events = Expected.Items(expected.events.map { Expected.Fields(mapOf("type" to it.type, "data" to it.data)) })
    return mismatches(events, JsonArray(parseEventStream(response.bodyAsText())), "${step.name}: events")
}

private fun Multipart.toFormData() = formData {
    fields.forEach { (name, value) -> append(name, value) }
    files.forEach { file ->
        append(
            file.field,
            Base64.getDecoder().decode(file.contentBase64),
            Headers.build { append(HttpHeaders.ContentDisposition, "filename=\"${file.filename}\"") },
        )
    }
}

private fun ExpectedAiRequest.asExpected() = Expected.Fields(
    mapOf(
        "capability" to Expected.Scalar(JsonPrimitive(capability)),
        "system" to Expected.Scalar(JsonPrimitive(system.text)),
        "user" to Expected.Scalar(JsonPrimitive(user.text)),
    ),
)

private fun ProviderCall.asJson(): JsonElement = buildJsonObject {
    put("capability", JsonPrimitive(capability))
    put("system", JsonPrimitive(system))
    put("user", JsonPrimitive(user))
}

private fun ExpectedUsageRow.asExpected() = Expected.Fields(
    mapOf(
        "meter" to meter, "provider" to provider, "model" to model, "inputTokens" to inputTokens,
        "cachedInputTokens" to cachedInputTokens, "outputTokens" to outputTokens, "cost" to cost, "priced" to priced,
    ),
)
