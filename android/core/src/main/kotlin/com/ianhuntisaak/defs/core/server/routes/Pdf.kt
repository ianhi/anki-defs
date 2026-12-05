package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.ClientError
import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.ai.userMessage
import com.ianhuntisaak.defs.core.cost.MissingApiKeyError
import com.ianhuntisaak.defs.core.pdf.ExtractJob
import com.ianhuntisaak.defs.core.pdf.PdfExtraction
import com.ianhuntisaak.defs.core.pdf.PdfScout
import com.ianhuntisaak.defs.core.pdf.ScoutOutcome
import com.ianhuntisaak.defs.core.pdf.plannedCalls
import com.ianhuntisaak.defs.core.prompts.toCompactPythonJson
import com.ianhuntisaak.defs.core.server.TokenUsage
import com.ianhuntisaak.defs.core.server.receiveJson
import com.ianhuntisaak.defs.core.server.receiveJsonObject
import com.ianhuntisaak.defs.core.server.respondEventStream
import com.ianhuntisaak.defs.core.server.respondJson
import com.ianhuntisaak.defs.core.server.respondSseRefusal
import com.ianhuntisaak.defs.core.text.PyStr
import com.ianhuntisaak.defs.core.text.pyLength
import com.ianhuntisaak.defs.core.text.stringOrNull
import com.ianhuntisaak.defs.core.tooLarge
import com.ianhuntisaak.defs.core.tooLargeMessage
import io.ktor.http.HttpStatusCode
import io.ktor.server.routing.Route
import io.ktor.server.routing.post
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/** The scout's answer: the client's sections with their classifications, and what the call cost. */
@Serializable
private class ScoutResponse(val sections: List<JsonObject>, val usage: TokenUsage)

/** What `POST /api/pdf/extract` answers when asked only for the call count. */
@Serializable
private class PlannedCallsResponse(val plannedCalls: Int)

/** One section of an extract request: the client's `PdfSection` fields the server reads. */
@Serializable
private class SectionText(val contentType: String? = null, val text: String? = null)

/** What `POST /api/pdf/extract` reads; any field may be absent or null. */
@Serializable
private class ExtractRequest(
    val primary: SectionText? = null,
    val supporting: List<SectionText>? = null,
    val tags: List<String>? = null,
    val deck: String? = null,
    val estimateOnly: Boolean? = null,
    /** Kept raw: only a JSON integer counts (see [requireConfirmation]). */
    val confirmedCalls: JsonElement? = null,
)

/**
 * The PDF routes: `POST /api/pdf/scout` (one paid call, at most one repair) and `POST
 * /api/pdf/extract` (the SSE job of [PdfExtraction], refused or estimated before any call). Matches
 * `routes/pdf.py`. Nothing here loops or retries; a breaker trip is the 429 handler's and the
 * stream's (`Sse.kt`).
 */
fun Route.pdfRoutes(backend: Backend) {
    val input = backend.shared.limits.input
    val pdf = backend.shared.limits.pdf
    val streamLimits = backend.shared.limits.stream
    val confirmAbove = backend.shared.limits.aiBreaker.confirmAboveCalls
    val scout = PdfScout(backend.ai, backend.prompts, pdf)
    val extraction = PdfExtraction(backend)

    post("/api/pdf/scout") {
        val body = call.receiveJsonObject(emptyIsObject = true)
        val sections = scoutSections(body["sections"], input.pdfScoutSections, input.pdfScoutJsonChars)
        val (_, language) = backend.languages.forRequestDeck(body["deck"].stringOrNull(), backend.settings.settings().languageSettings)
        val outcome = try {
            scout.classify(sections, language)
        } catch (e: AiRequestException.Rejected) {
            throw ClientError(e.status, e.userMessage())
        } catch (e: AiRequestException.Unreachable) {
            throw ClientError(HttpStatusCode.InternalServerError.value, "Scout failed: ${e.message}")
        } catch (e: MissingApiKeyError) {
            throw ClientError(HttpStatusCode.InternalServerError.value, e.message.orEmpty())
        }
        when (outcome) {
            is ScoutOutcome.Classified -> call.respondJson(ScoutResponse(outcome.sections, TokenUsage.of(outcome.usage)))
            is ScoutOutcome.Unreadable -> throw ClientError(HttpStatusCode.InternalServerError.value, "Scout failed: ${outcome.reason}")
        }
    }

    post("/api/pdf/extract") {
        val request = call.receiveJson<ExtractRequest>()
        val contentType = request.primary?.contentType.orEmpty()
        val primaryText = request.primary?.text.orEmpty()
        if (contentType.isEmpty() || primaryText.isEmpty()) {
            return@post call.respondSseRefusal(HttpStatusCode.BadRequest, "primary.contentType and text required")
        }
        if (contentType == "exercise") {
            return@post call.respondSseRefusal(HttpStatusCode.BadRequest, "Exercise sections cannot be extracted yet.")
        }
        val glossaryText = supportingText(request.supporting.orEmpty())
        for ((what, text) in listOf("primary text" to primaryText, "supporting text" to glossaryText)) {
            val size = text.pyLength()
            if (size > input.pdfExtractChars) {
                return@post call.respondSseRefusal(HttpStatusCode.BadRequest, tooLargeMessage(what, size, input.pdfExtractChars))
            }
        }
        val planned = plannedCalls(contentType, primaryText, glossaryText, pdf.batchLines)
        if (request.estimateOnly == true) {
            // Count only: lets the client ask the user to confirm before any AI call.
            return@post call.respondJson(PlannedCallsResponse(planned))
        }
        requireConfirmation(request.confirmedCalls, planned, confirmAbove)?.let {
            return@post call.respondJson(it, HttpStatusCode.Conflict)
        }
        val job = ExtractJob(contentType, primaryText, glossaryText, cleanTags(request.tags.orEmpty()), request.deck, planned)
        call.respondEventStream(streamLimits, extraction.events(job))
    }
}

/**
 * The scout request's sections, checked: a non-empty list of objects that each have a non-empty
 * string `id`, within the count and size limits (a 400 each, before any AI call). The size is the
 * length of the outline as Python's `json.dumps(sections, ensure_ascii=False)` writes it.
 */
private fun scoutSections(element: JsonElement?, maxSections: Int, maxChars: Int): List<JsonObject> {
    val empty = element == null || element is JsonNull || (element is JsonArray && element.isEmpty()) ||
        (element is JsonObject && element.isEmpty()) || (element is JsonPrimitive && element.isString && element.content.isEmpty())
    if (empty) throw ClientError(400, "sections is required")
    val sections = (element as? JsonArray)?.map { it as? JsonObject }
    if (sections == null || sections.any { it?.get("id").stringOrNull().isNullOrEmpty() }) {
        throw ClientError(400, "each section needs a string id")
    }
    if (sections.size > maxSections) throw tooLarge("sections", sections.size, maxSections, "sections")
    val size = JsonArray(sections.filterNotNull()).toCompactPythonJson().pyLength()
    if (size > maxChars) throw tooLarge("sections", size, maxChars)
    return sections.filterNotNull()
}

/** The text of the sections that go with the primary one, glossary and vocab first. */
private fun supportingText(supporting: List<SectionText>): String {
    val (preferred, others) = supporting.partition { it.contentType == "glossary" || it.contentType == "vocab" }
    return (preferred + others).mapNotNull { it.text?.takeIf(String::isNotEmpty) }.joinToString("\n\n")
}

/** The tags stripped, without blanks or repeats, in order. */
private fun cleanTags(tags: List<String>): List<String> = tags.map(PyStr::strip).filter { it.isNotEmpty() }.distinct()
