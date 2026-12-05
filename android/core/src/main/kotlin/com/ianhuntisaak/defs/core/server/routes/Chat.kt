package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.ClientError
import com.ianhuntisaak.defs.core.ai.DistractorOutcome
import com.ianhuntisaak.defs.core.anki.Distractor
import com.ianhuntisaak.defs.core.ai.ShortenOutcome
import com.ianhuntisaak.defs.core.ai.distractors
import com.ianhuntisaak.defs.core.ai.relemmatize
import com.ianhuntisaak.defs.core.ai.shorten
import com.ianhuntisaak.defs.core.server.ServerEvent
import com.ianhuntisaak.defs.core.server.StreamLimits
import com.ianhuntisaak.defs.core.server.TokenUsage
import com.ianhuntisaak.defs.core.server.frame
import com.ianhuntisaak.defs.core.server.receiveJson
import com.ianhuntisaak.defs.core.server.respondEventStream
import com.ianhuntisaak.defs.core.server.respondJson
import com.ianhuntisaak.defs.core.server.tooLarge
import com.ianhuntisaak.defs.core.server.tooLargeMessage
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

/** The status a failed provider call has on `/api/chat/shorten`; the other helpers answer 500. */
private const val SHORTEN_FAILED_STATUS = 502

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

    suspend fun deckLanguage(requested: String?) =
        backend.languages.forRequestDeck(requested, backend.settings.settings().languageSettings)

    post("/api/chat/stream") {
        val request = call.receiveJson<ChatStreamRequest>()
        val size = request.newMessage.codePointCount(0, request.newMessage.length)
        val refusal = when {
            request.newMessage.isEmpty() -> "newMessage is required"
            size > limits.chatMessageChars -> tooLargeMessage("newMessage", size, limits.chatMessageChars)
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
        if (sentence.isEmpty() || word.isEmpty()) throw ClientError(400, "sentence and word are required")
        requireWithin("sentence", sentence, limits.shortenSentenceChars)
        previous?.let { requireWithin("previous", it, limits.shortenNoteChars) }
        note?.let { requireWithin("note", it, limits.shortenNoteChars) }
        val language = deckLanguage(body.deck).language
        val prompt = backend.prompts.shorten(sentence, word, language, previous, note)
        when (val outcome = aiCall(SHORTEN_FAILED_STATUS) { backend.ai.shorten(prompt, sentence) }) {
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
            throw ClientError(400, "word, sentence, and definition are required")
        }
        val prompt = backend.prompts.distractors(body.word, body.sentence, body.definition, deckLanguage(body.deck).language)
        val outcome = aiCall(HttpStatusCode.InternalServerError.value, { "Failed to generate distractors: $it" }) {
            backend.ai.distractors(prompt, body.word)
        }
        when (outcome) {
            is DistractorOutcome.Ready -> call.respondJson(DistractorsResponse(outcome.distractors))
            is DistractorOutcome.Unusable -> throw ClientError(500, "Failed to generate distractors: ${outcome.reason}")
        }
    }

    post("/api/chat/relemmatize") {
        val body = call.receiveJson<RelemmatizeRequest>()
        if (body.word.isEmpty()) throw ClientError(400, "word is required")
        val prompt = backend.prompts.relemmatize(body.word, body.sentence, deckLanguage(body.deck).language)
        call.respondJson(aiCall(HttpStatusCode.InternalServerError.value, { "Failed to relemmatize word" }) { backend.ai.relemmatize(prompt, body.word) })
    }
}

/** Refuses a [value] of more than [limit] code points with a 400. */
private fun requireWithin(name: String, value: String, limit: Int) {
    val size = value.codePointCount(0, value.length)
    if (size > limit) throw tooLarge(name, size, limit)
}
