package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.ai.DistractorOutcome
import com.ianhuntisaak.defs.core.anki.Distractor
import com.ianhuntisaak.defs.core.ai.ShortenOutcome
import com.ianhuntisaak.defs.core.ai.distractors
import com.ianhuntisaak.defs.core.ai.relemmatize
import com.ianhuntisaak.defs.core.ai.shorten
import com.ianhuntisaak.defs.core.ai.userMessage
import com.ianhuntisaak.defs.core.cost.MissingApiKeyError
import com.ianhuntisaak.defs.core.server.ServerEvent
import com.ianhuntisaak.defs.core.server.StreamLimits
import com.ianhuntisaak.defs.core.server.TokenUsage
import com.ianhuntisaak.defs.core.server.frame
import com.ianhuntisaak.defs.core.server.receiveJson
import com.ianhuntisaak.defs.core.server.respondError
import com.ianhuntisaak.defs.core.server.respondEventStream
import com.ianhuntisaak.defs.core.server.respondJson
import com.ianhuntisaak.defs.core.server.tooLarge
import com.ianhuntisaak.defs.core.shared.DataFile
import com.ianhuntisaak.defs.core.text.PyStr
import io.ktor.http.ContentType
import io.ktor.http.HttpStatusCode
import io.ktor.server.response.respondText
import io.ktor.server.routing.Route
import io.ktor.server.routing.post
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/** The input caps of the chat routes (`input` section of `limits.json`), checked before any AI call. */
private class ChatLimits(val chatMessageChars: Int, val shortenSentenceChars: Int, val shortenNoteChars: Int) {
    @Serializable
    private class Input(val chatMessageChars: Int, val shortenSentenceChars: Int, val shortenNoteChars: Int)

    @Serializable
    private class File(val input: Input)

    companion object {
        fun parse(limitsJson: String): ChatLimits =
            Json { ignoreUnknownKeys = true }.decodeFromString<File>(limitsJson).input.let {
                ChatLimits(it.chatMessageChars, it.shortenSentenceChars, it.shortenNoteChars)
            }
    }
}

@Serializable
private class ShortenRequest(
    val sentence: String? = null,
    val word: String? = null,
    val previous: String? = null,
    val note: String? = null,
    val deck: String? = null,
)

@Serializable
private data class ShortenResponse(
    val shortenedSentence: String,
    val shortenedTranslation: String,
    val usage: TokenUsage,
)

@Serializable
private data class ShortenFailure(val error: String, val usage: TokenUsage)

@Serializable
private class DistractorsRequest(
    val word: String = "",
    val sentence: String = "",
    val definition: String = "",
    val deck: String? = null,
)

@Serializable
private data class DistractorsResponse(val distractors: List<Distractor>)

@Serializable
private class RelemmatizeRequest(val word: String = "", val sentence: String? = null, val deck: String? = null)

private const val MAX_STATUS_BAD_GATEWAY = 502

/**
 * The chat routes: the card stream and the three single-call helpers. Matches `routes/chat.py`.
 * Each paid route makes one call per request (the stream may add one JSON repair) and none retries;
 * a breaker trip is the 429 handler's (`WebApp.kt`) and the stream's (`Sse.kt`).
 */
fun Route.chatRoutes(backend: Backend) {
    val limitsJson = backend.shared.data(DataFile.Limits)
    val limits = ChatLimits.parse(limitsJson)
    val streamLimits = StreamLimits.parse(limitsJson)
    val chat = ChatStream(backend)

    post("/api/chat/stream") {
        val request = call.receiveJson<ChatStreamRequest>()
        val refusal = when {
            request.newMessage.isEmpty() -> "newMessage is required"
            request.newMessage.codePointCount(0, request.newMessage.length) > limits.chatMessageChars ->
                tooLarge("newMessage", request.newMessage.codePointCount(0, request.newMessage.length), limits.chatMessageChars).message
            else -> null
        }
        if (refusal != null) {
            call.respondText(ServerEvent.Error(refusal).frame(), ContentType.Text.EventStream, HttpStatusCode.BadRequest)
        } else {
            call.respondEventStream(streamLimits, chat.events(request))
        }
    }

    post("/api/chat/shorten") {
        val body = call.receiveJson<ShortenRequest>()
        val sentence = PyStr.strip(body.sentence.orEmpty())
        val word = PyStr.strip(body.word.orEmpty())
        val previous = PyStr.strip(body.previous.orEmpty()).ifEmpty { null }
        val note = PyStr.strip(body.note.orEmpty()).ifEmpty { null }
        if (sentence.isEmpty() || word.isEmpty()) {
            return@post call.respondError(HttpStatusCode.BadRequest, "sentence and word are required")
        }
        sizeRefusal("sentence", sentence, limits.shortenSentenceChars)?.let { return@post call.respondError(HttpStatusCode.BadRequest, it) }
        for ((name, value) in listOf("previous" to previous, "note" to note)) {
            value?.let { sizeRefusal(name, it, limits.shortenNoteChars) }?.let { return@post call.respondError(HttpStatusCode.BadRequest, it) }
        }
        val settings = backend.settings.settings().languageSettings
        val language = backend.languages.forDeck(body.deck?.takeIf { it.isNotEmpty() } ?: settings.chatDeck(), settings)
        val prompt = backend.prompts.shorten(sentence, word, language, previous, note)
        val outcome = try {
            backend.ai.shorten(prompt, sentence)
        } catch (e: AiRequestException) {
            return@post call.respondError(HttpStatusCode.fromValue(MAX_STATUS_BAD_GATEWAY), e.userMessage())
        } catch (e: MissingApiKeyError) {
            return@post call.respondError(HttpStatusCode.InternalServerError, e.message.orEmpty())
        }
        when (outcome) {
            is ShortenOutcome.Made -> call.respondJson(
                ShortenResponse(outcome.shortening.sentence, outcome.shortening.translation, TokenUsage.of(outcome.usage)),
            )
            is ShortenOutcome.Unusable -> call.respondJson(
                ShortenFailure("Couldn't make a shorter sentence that keeps the word.", TokenUsage.of(outcome.usage)),
                HttpStatusCode.UnprocessableEntity,
            )
        }
    }

    post("/api/chat/distractors") {
        val body = call.receiveJson<DistractorsRequest>()
        if (body.word.isEmpty() || body.sentence.isEmpty() || body.definition.isEmpty()) {
            return@post call.respondError(HttpStatusCode.BadRequest, "word, sentence, and definition are required")
        }
        val settings = backend.settings.settings().languageSettings
        val language = backend.languages.forDeck(body.deck?.takeIf { it.isNotEmpty() } ?: settings.chatDeck(), settings)
        val prompt = backend.prompts.distractors(body.word, body.sentence, body.definition, language)
        val outcome = try {
            backend.ai.distractors(prompt, body.word)
        } catch (e: AiRequestException) {
            return@post call.respondError(HttpStatusCode.InternalServerError, e.userMessage())
        } catch (e: MissingApiKeyError) {
            return@post call.respondError(HttpStatusCode.InternalServerError, "Failed to generate distractors: ${e.message}")
        }
        when (outcome) {
            is DistractorOutcome.Ready -> call.respondJson(DistractorsResponse(outcome.distractors))
            is DistractorOutcome.Unusable ->
                call.respondError(HttpStatusCode.InternalServerError, "Failed to generate distractors: ${outcome.reason}")
        }
    }

    post("/api/chat/relemmatize") {
        val body = call.receiveJson<RelemmatizeRequest>()
        if (body.word.isEmpty()) return@post call.respondError(HttpStatusCode.BadRequest, "word is required")
        val settings = backend.settings.settings().languageSettings
        val language = backend.languages.forDeck(body.deck?.takeIf { it.isNotEmpty() } ?: settings.chatDeck(), settings)
        val prompt = backend.prompts.relemmatize(body.word, body.sentence, language)
        try {
            call.respondJson(backend.ai.relemmatize(prompt, body.word))
        } catch (e: AiRequestException) {
            call.respondError(HttpStatusCode.InternalServerError, e.userMessage())
        } catch (e: MissingApiKeyError) {
            call.respondError(HttpStatusCode.InternalServerError, "Failed to relemmatize word")
        }
    }
}

/** The 400 message when [value] is over [limit] code points, else null. */
private fun sizeRefusal(name: String, value: String, limit: Int): String? {
    val size = value.codePointCount(0, value.length)
    return if (size > limit) tooLarge(name, size, limit).message else null
}
