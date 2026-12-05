package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.ai.gradedStory
import com.ianhuntisaak.defs.core.ai.userMessage
import com.ianhuntisaak.defs.core.anki.AnkiUnavailable
import com.ianhuntisaak.defs.core.anki.studiedWords
import com.ianhuntisaak.defs.core.cost.MissingApiKeyError
import com.ianhuntisaak.defs.core.db.NewPage
import com.ianhuntisaak.defs.core.db.NewText
import com.ianhuntisaak.defs.core.db.StorageError
import com.ianhuntisaak.defs.core.prompts.PromptPair
import com.ianhuntisaak.defs.core.prompts.StoryRequest
import com.ianhuntisaak.defs.core.reader.Matcher
import com.ianhuntisaak.defs.core.reader.PageOrigin
import com.ianhuntisaak.defs.core.reader.StoryLevel
import com.ianhuntisaak.defs.core.reader.StoryMeta
import com.ianhuntisaak.defs.core.reader.StoryReading
import com.ianhuntisaak.defs.core.reader.TextKind
import com.ianhuntisaak.defs.core.reader.cleanStory
import com.ianhuntisaak.defs.core.reader.codeNewWords
import com.ianhuntisaak.defs.core.reader.lemmasOf
import com.ianhuntisaak.defs.core.reader.promptWords
import com.ianhuntisaak.defs.core.server.ServerEvent
import com.ianhuntisaak.defs.core.server.TokenUsage
import com.ianhuntisaak.defs.core.server.requestJson
import com.ianhuntisaak.defs.core.server.respondEventStream
import com.ianhuntisaak.defs.core.server.respondSseRefusal
import com.ianhuntisaak.defs.core.shared.InputLimits
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import com.ianhuntisaak.defs.core.settings.Settings
import com.ianhuntisaak.defs.core.settings.StoryLimits
import com.ianhuntisaak.defs.core.text.codePointLength
import com.ianhuntisaak.defs.core.text.longOrNull
import com.ianhuntisaak.defs.core.text.stringOrNull
import com.ianhuntisaak.defs.core.text.trimSpace
import com.ianhuntisaak.defs.core.tooLargeMessage
import io.ktor.http.HttpStatusCode
import io.ktor.server.request.receiveText
import io.ktor.server.routing.Route
import io.ktor.server.routing.post
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.flowOn
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject

/** A validated `POST /api/reader/story` request. */
class NewStoryRequest(
    val deck: String,
    val lengthWords: Int,
    val targetKnownPct: Int,
    val level: StoryLevel,
    val topic: String,
    val targetWords: List<String>,
)

/** A request read for what it asks, or the message of the 400 that refuses it. Nothing paid or read from Anki yet. */
sealed interface StoryRequestReading {
    data class Valid(val request: NewStoryRequest) : StoryRequestReading

    data class Refused(val message: String) : StoryRequestReading
}

/**
 * Reads the body of a story request, the first refusal winning, in Python's order. A missing
 * (or null) `targetKnownPct` or `level` takes [settings]' default. Matches `routes/story._parse_request`.
 */
fun readStoryRequest(body: JsonElement?, settings: Settings, story: StoryLimits, input: InputLimits): StoryRequestReading {
    fun refuse(message: String) = StoryRequestReading.Refused(message)
    val fields = body as? JsonObject ?: return refuse("request body must be a JSON object")

    val deck = fields["deck"].stringOrNull()?.trimSpace()?.ifEmpty { null } ?: return refuse("deck is required")
    if (deck.codePointLength() > input.deckNameChars) {
        return refuse(tooLargeMessage("deck name", deck.codePointLength(), input.deckNameChars))
    }

    val lengthWords = fields["lengthWords"].longOrNull()?.toInt()?.takeIf { it.toLong() == fields["lengthWords"].longOrNull() && it in story.lengths }
        ?: return refuse("lengthWords must be one of ${story.lengths.joinToString(", ")}")

    val rawPct = fields["targetKnownPct"]?.takeUnless { it is JsonNull }
    val pct = if (rawPct == null) {
        story.clampPercent(settings.storyTargetKnownPct.toDouble())
    } else {
        rawPct.longOrNull()?.takeIf { it in story.knownPctMin..story.knownPctMax }?.toInt()
            ?: return refuse("targetKnownPct must be an integer from ${story.knownPctMin} to ${story.knownPctMax}")
    }

    val rawLevel = fields["level"]?.takeUnless { it is JsonNull }
    val levelName = if (rawLevel == null) {
        story.normalizeLevel(settings.storyLevel)
    } else {
        rawLevel.stringOrNull()?.takeIf { it in story.levels } ?: return refuse("level must be one of ${story.levels.joinToString(", ")}")
    }

    val rawTopic = fields["topic"]?.takeUnless { it is JsonNull }
    val topic = if (rawTopic == null) "" else rawTopic.stringOrNull()?.trimSpace() ?: return refuse("topic must be a string")
    if (topic.codePointLength() > input.storyTopicChars) {
        return refuse(tooLargeMessage("topic", topic.codePointLength(), input.storyTopicChars))
    }

    val rawWords = fields["targetWords"]?.takeUnless { it is JsonNull }
    val listed = if (rawWords == null) emptyList() else (rawWords as? JsonArray)?.map { it.stringOrNull() }
    if (listed == null || listed.any { it == null }) return refuse("targetWords must be a list of strings")
    val targetWords = listed.filterNotNull().map { it.trimSpace() }.filter { it.isNotEmpty() }
    if (targetWords.size > input.storyTargetWords) {
        return refuse("too many target words (got ${targetWords.size}, max ${input.storyTargetWords})")
    }
    val longest = targetWords.maxOfOrNull { it.codePointLength() } ?: 0
    if (longest > input.storyTargetWordChars) return refuse(tooLargeMessage("a target word", longest, input.storyTargetWordChars))

    return StoryRequestReading.Valid(NewStoryRequest(deck, lengthWords, pct, StoryLevel.valueOf(levelName), topic, targetWords))
}

/** What one story request needs once its deck is read: the prompt and the free known-word check. */
private class StoryJob(val request: NewStoryRequest, val language: LanguageDefinition, val prompt: PromptPair, val matcher: Matcher)

/**
 * `POST /api/reader/story`: a story written for the deck's studied words, saved as a Text. Matches
 * `routes/story.py`.
 *
 * Cost safety: one paid call per request plus at most one JSON repair, and only after the request
 * validated and the free known-word read passed. Nothing here loops or retries; the client's
 * "Try again" is a new request. A breaker trip propagates to the stream.
 */
fun Route.storyRoutes(backend: Backend) {
    val limits = backend.shared.limits

    post("/api/reader/story") {
        val body = try {
            requestJson.parseToJsonElement(call.receiveText())
        } catch (_: SerializationException) {
            null
        }
        val settings = backend.settings.settings()
        val request = when (val reading = readStoryRequest(body, settings, limits.story, limits.input)) {
            is StoryRequestReading.Refused -> return@post call.respondSseRefusal(HttpStatusCode.BadRequest, reading.message)
            is StoryRequestReading.Valid -> reading.request
        }
        val language = backend.languages.forDeck(request.deck, settings.languageSettings)
        val known = try {
            backend.anki.knownWords(request.deck)
        } catch (e: AnkiUnavailable) {
            return@post call.respondSseRefusal(HttpStatusCode.InternalServerError, e.message.orEmpty())
        }
        val studied = known.headwords.size + known.forms.size
        if (studied < limits.story.minKnownWords) {
            return@post call.respondSseRefusal(
                HttpStatusCode.BadRequest,
                "${language.name} has $studied studied words; a story needs at least ${limits.story.minKnownWords}. Study more cards first.",
            )
        }
        val studiedSet = known.studiedWords() + backend.lexicon.lemmas(language.code).lemmasOf(known.headwords)
        val job = StoryJob(
            request,
            language,
            backend.prompts.gradedStory(
                StoryRequest(known.promptWords(limits.story.maxPromptWords), request.lengthWords, request.targetKnownPct, request.level.name, request.topic, request.targetWords),
                language,
            ),
            Matcher(studiedSet, language),
        )
        call.respondEventStream(limits.stream, storyEvents(backend, job))
    }
}

private fun storyEvents(backend: Backend, job: StoryJob): Flow<ServerEvent> = flow {
    val limits = backend.shared.limits
    try {
        val completion = backend.ai.gradedStory(job.prompt, limits.story.maxOutputTokens)
        val usage = ServerEvent.Usage(TokenUsage.of(completion.usage))
        val story = when (val reading = cleanStory(completion.parsed, limits.story, limits.tts.maxSpeakChars)) {
            is StoryReading.Unusable -> {
                // The call was paid for and recorded: say so, then fail.
                emit(usage)
                emit(ServerEvent.Error(reading.reason))
                return@flow
            }
            is StoryReading.Story -> reading.story
        }
        val request = job.request
        val newWords = codeNewWords(story.paragraphs, job.matcher, backend.lemmaIndex.read(job.language), story.glosses, limits.story.maxNewWords)
        // One page: the paragraphs stay blank-line separated, so per-paragraph audio splits them again.
        val saved = backend.texts.createText(
            NewText(
                language = job.language.code,
                title = story.title,
                kind = TextKind.Story,
                titleTranslation = story.titleTranslation.ifEmpty { null },
                story = StoryMeta(
                    lengthWords = request.lengthWords,
                    targetKnownPct = request.targetKnownPct,
                    level = request.level,
                    topic = request.topic.ifEmpty { null },
                    targetWords = request.targetWords.ifEmpty { null },
                    newWords = newWords,
                ),
            ),
            listOf(NewPage(story.paragraphs.joinToString("\n\n"), PageOrigin.Story)),
        )
        emit(ServerEvent.Story(saved))
        emit(usage)
        emit(ServerEvent.Done())
    } catch (e: AiRequestException) {
        emit(ServerEvent.Error(e.userMessage()))
    } catch (e: MissingApiKeyError) {
        emit(ServerEvent.Error(e.message.orEmpty()))
    } catch (e: StorageError) {
        emit(ServerEvent.Error(e.message.orEmpty()))
    }
}.flowOn(Dispatchers.IO)
