package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.ClientError
import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.ai.ClozeOutcome
import com.ianhuntisaak.defs.core.ai.ExtractedPair
import com.ianhuntisaak.defs.core.ai.PairsOutcome
import com.ianhuntisaak.defs.core.ai.clozeItems
import com.ianhuntisaak.defs.core.ai.extractPairs
import com.ianhuntisaak.defs.core.ai.transcribeCloze
import com.ianhuntisaak.defs.core.ai.userMessage
import com.ianhuntisaak.defs.core.cards.PhotoCards
import com.ianhuntisaak.defs.core.cards.generateCalls
import com.ianhuntisaak.defs.core.cost.ImageInput
import com.ianhuntisaak.defs.core.cost.MissingApiKeyError
import com.ianhuntisaak.defs.core.db.Upload
import com.ianhuntisaak.defs.core.language.withoutLeadingParticle
import com.ianhuntisaak.defs.core.prompts.WordDefinition
import com.ianhuntisaak.defs.core.prompts.clozeExtract
import com.ianhuntisaak.defs.core.prompts.clozeTranscribe
import com.ianhuntisaak.defs.core.prompts.photoExtract
import com.ianhuntisaak.defs.core.server.TokenUsage
import com.ianhuntisaak.defs.core.server.receiveForm
import com.ianhuntisaak.defs.core.server.receiveJsonObject
import com.ianhuntisaak.defs.core.server.respondEventStream
import com.ianhuntisaak.defs.core.server.respondJson
import com.ianhuntisaak.defs.core.server.respondSseRefusal
import com.ianhuntisaak.defs.core.text.booleanOrNull
import com.ianhuntisaak.defs.core.text.codePointLength
import com.ianhuntisaak.defs.core.text.stringOrNull
import com.ianhuntisaak.defs.core.text.trimSpace
import com.ianhuntisaak.defs.core.tooLarge
import com.ianhuntisaak.defs.core.server.MultipartForm
import io.ktor.http.HttpStatusCode
import io.ktor.server.application.ApplicationCall
import io.ktor.server.routing.Route
import io.ktor.server.routing.post
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import java.util.Base64

/** The pairs of a photo with what the deck already holds, and what the call cost. */
@Serializable
private class ExtractResponse(val pairs: List<JsonObject>, val usage: TokenUsage)

@Serializable
private class TranscribeResponse(val transcription: String, val usage: TokenUsage)

@Serializable
private class ClozeResponse(val items: List<JsonElement>, val unsupported: List<JsonElement>, val usage: TokenUsage)

/** The fields of an existing note that hold its definition, first non-empty wins. */
private val DEFINITION_FIELDS = listOf("Definition", "Definitions 1", "Back")

/**
 * The photo routes: `POST /api/photo/extract` and `cloze-transcribe` (one vision call per tap),
 * `cloze-extract` (one call plus at most one repair) and `generate` (the SSE job of [PhotoCards],
 * estimated or refused before any call). Matches `routes/photo.py`. An upload is checked (400)
 * before any AI call; nothing here loops or retries, and a breaker trip is the 429 handler's and the
 * stream's (`Sse.kt`).
 */
fun Route.photoRoutes(backend: Backend) {
    val limits = backend.shared.limits
    val confirmAbove = limits.aiBreaker.confirmAboveCalls
    val chunkSize = limits.photo.generateChunkSize
    val cards = PhotoCards(backend)

    /** The one photo of the request and its form, checked before any AI call. */
    suspend fun ApplicationCall.photo(): Pair<Upload, MultipartForm> {
        val form = receiveForm(mapOf("image" to limits.input.photoBytes))
        return readPhotos(form, maxCount = 1, maxBytes = limits.input.photoBytes).single() to form
    }

    post("/api/photo/extract") {
        val (upload, form) = call.photo()
        val deck = form.field("deck")
        val languageSettings = backend.settings.settings().languageSettings
        val (_, language) = backend.languages.forRequestDeck(deck, languageSettings)
        val outcome = paidCall("Failed to extract vocab from image") {
            backend.ai.extractPairs(backend.prompts.photoExtract(language, form.field("instructions")), upload.asImage())
        }
        when (outcome) {
            is PairsOutcome.NotJson ->
                throw ClientError(500, "Failed to extract vocab from image: the reply was not valid JSON")
            is PairsOutcome.Pairs -> {
                val pairs = outcome.pairs.map { pair ->
                    val existing = if (deck.isEmpty()) null else backend.anki.searchWord(pair.word, deck)
                        ?: language.withoutLeadingParticle(pair.word)?.let { backend.anki.searchWord(it, deck) }
                    pair.toJson(existing?.let { note -> DEFINITION_FIELDS.firstNotNullOfOrNull { note.fields[it]?.value?.takeIf(String::isNotEmpty) }.orEmpty() })
                }
                call.respondJson(ExtractResponse(pairs, TokenUsage.of(outcome.usage)))
            }
        }
    }

    post("/api/photo/cloze-transcribe") {
        val (upload, _) = call.photo()
        val read = paidCall("Failed to transcribe image") {
            backend.ai.transcribeCloze(backend.prompts.clozeTranscribe(), upload.asImage())
        }
        call.respondJson(TranscribeResponse(read.text, TokenUsage.of(read.usage)))
    }

    post("/api/photo/cloze-extract") {
        val body = call.receiveJsonObject(emptyIsObject = true)
        val transcription = body["transcription"].stringOrNull()?.trimSpace().orEmpty()
        if (transcription.isEmpty()) throw ClientError(400, "transcription is required")
        val size = transcription.codePointLength()
        if (size > limits.input.transcriptionChars) throw tooLarge("transcription", size, limits.input.transcriptionChars)
        val settings = backend.settings.settings()
        val (_, language) = backend.languages.forRequestDeck(body["deck"].stringOrNull(), settings.languageSettings)
        val prompt = backend.prompts.clozeExtract(transcription, language, settings.showTransliteration)
        when (val outcome = paidCall("Failed to extract cloze items") { backend.ai.clozeItems(prompt) }) {
            is ClozeOutcome.NotJson ->
                throw ClientError(500, "Failed to extract cloze items: the reply was not valid JSON")
            is ClozeOutcome.Items -> call.respondJson(ClozeResponse(outcome.items, outcome.unsupported, TokenUsage.of(outcome.usage)))
        }
    }

    post("/api/photo/generate") {
        val body = call.receiveJsonObject(emptyIsObject = true)
        val entries = (body["pairs"] as? JsonArray).orEmpty()
        if (entries.isEmpty()) return@post call.respondSseRefusal(HttpStatusCode.BadRequest, "pairs is required")
        val pairs = entries.map { entry ->
            val word = (entry as? JsonObject)?.get("word").stringOrNull()
                ?: return@post call.respondSseRefusal(HttpStatusCode.BadRequest, "each pair needs a word")
            WordDefinition(word, (entry as JsonObject)["definition"].stringOrNull().orEmpty())
        }
        val planned = generateCalls(pairs.size, chunkSize)
        if (body["estimateOnly"].booleanOrNull() == true) {
            // Count only: lets the client ask the user to confirm before any AI call.
            return@post call.respondJson(PlannedCallsResponse(planned))
        }
        requireConfirmation(body["confirmedCalls"], planned, confirmAbove)?.let {
            return@post call.respondJson(it, HttpStatusCode.Conflict)
        }
        call.respondEventStream(limits.stream, cards.events(body["deck"].stringOrNull(), pairs))
    }
}

private fun Upload.asImage() = ImageInput(Base64.getEncoder().encodeToString(bytes), type.mime)

/** A pair as the client reads it; [existingDefinition] is null when the deck has no note for it, `""` when the note has no definition. */
private fun ExtractedPair.toJson(existingDefinition: String?): JsonObject = buildJsonObject {
    put("word", JsonPrimitive(word))
    put("definition", JsonPrimitive(definition))
    if (existingDefinition != null) {
        put("alreadyExists", JsonPrimitive(true))
        if (existingDefinition.isNotEmpty()) put("existingDefinition", JsonPrimitive(existingDefinition))
    }
}

/**
 * Runs one paid call of a plain route: a provider failure is a [ClientError] with its status and
 * message (a network failure a 500 saying [failure]), a missing key a 500. A breaker trip is neither;
 * it propagates to the 429 handler.
 */
private inline fun <T> paidCall(failure: String, call: () -> T): T =
    try {
        call()
    } catch (e: AiRequestException.Rejected) {
        throw ClientError(e.status, e.userMessage())
    } catch (e: AiRequestException.Unreachable) {
        throw ClientError(500, "$failure: ${e.message}")
    } catch (e: MissingApiKeyError) {
        throw ClientError(MISSING_KEY_STATUS, e.message.orEmpty())
    }
