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
import io.ktor.client.statement.readRawBytes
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
            val variables = Variables()
            scenario.steps.forEach { diffs += runStep(client, it, variables) }
            diffs += mismatches(
                Expected.Items(scenario.expectAiRequests.map { it.asExpected() }),
                JsonArray(world.aiRequests().map { it.asJson() }),
                "AI requests",
            )
            diffs += mismatches(
                Expected.Items(scenario.expectTtsRequests.map { it.asExpected() }),
                JsonArray(world.speechRequests()),
                "TTS requests",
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

private suspend fun runStep(client: HttpClient, step: Step, variables: Variables): List<String> {
    val request = try {
        step.request.filled(variables)
    } catch (e: UnknownVariable) {
        return listOf("${step.name}: ${e.message}")
    }
    val response = client.request(request.path) {
        method = HttpMethod.parse(request.method.name)
        request.json?.let {
            contentType(ContentType.Application.Json)
            setBody(it.toString())
        }
        request.multipart?.let { setBody(MultiPartFormDataContent(it.toFormData())) }
    }
    val isJson = response.contentType()?.match(ContentType.Application.Json) == true
    val captured = if (isJson) Json.parseToJsonElement(response.bodyAsText()) else null
    val captureDiffs = step.capture.mapNotNull { (name, path) ->
        val found = captured?.captureAt(path)
        if (found == null) {
            "${step.name}: capture '$name': nothing at '$path'"
        } else {
            variables[name] = found
            null
        }
    }
    val expected: ExpectedResponse
    val status: Expected
    try {
        expected = step.expect.resolve(variables)
        status = variables.fill(step.expect.status)
    } catch (e: UnknownVariable) {
        return captureDiffs + "${step.name}: ${e.message}"
    }
    val statusDiffs = mismatches(status, JsonPrimitive(response.status.value), "${step.name}: status")
    return captureDiffs + statusDiffs + when (expected) {
        is ExpectedResponse.Json -> jsonDiffs(step, expected, captured, response)
        is ExpectedResponse.EventStream -> streamDiffs(step, expected, response)
        is ExpectedResponse.File -> fileDiffs(step, expected, response)
    }
}

private fun StepExpectation.resolve(variables: Variables): ExpectedResponse = when {
    body != null -> ExpectedResponse.Json(variables.fill(body), subset = false, bodyAbsent)
    bodySubset != null -> ExpectedResponse.Json(variables.fill(bodySubset), subset = true, bodyAbsent)
    bodyBase64 != null -> ExpectedResponse.File(checkNotNull(contentType), Base64.getDecoder().decode(bodyBase64))
    else -> ExpectedResponse.EventStream(events.orEmpty().map { ExpectedEvent(variables.fill(it.type), variables.fill(it.data)) })
}

private fun ScenarioRequest.filled(variables: Variables) = ScenarioRequest(
    method = method,
    path = variables.fill(path),
    json = json?.let(variables::fill),
    multipart = multipart?.let { mp -> Multipart(mp.fields.mapValues { variables.fill(it.value) }, mp.files) },
)

private fun jsonDiffs(step: Step, expected: ExpectedResponse.Json, body: JsonElement?, response: HttpResponse): List<String> {
    if (body == null) return listOf("${step.name}: expected JSON, got ${response.contentType()}")
    val absent = expected.absent.filter { body is JsonObject && it in body }
        .map { "${step.name}: body has '$it', which must be absent" }
    return mismatches(expected.body, body, "${step.name}: body", expected.subset) + absent
}

private suspend fun fileDiffs(step: Step, expected: ExpectedResponse.File, response: HttpResponse): List<String> {
    val type = response.contentType()?.withoutParameters()?.toString()
    val bytes = response.readRawBytes()
    return listOfNotNull(
        "${step.name}: expected ${expected.contentType}, got $type".takeIf { type != expected.contentType },
        "${step.name}: the response bytes differ (${bytes.size} bytes)".takeIf { !bytes.contentEquals(expected.bytes) },
    )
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

private fun ExpectedSpeechRequest.asExpected() =
    Expected.Fields(mapOf("provider" to provider, "text" to text, "locale" to locale, "voice" to voice))
