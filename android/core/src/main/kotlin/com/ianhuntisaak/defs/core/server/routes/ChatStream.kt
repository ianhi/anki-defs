package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.ai.Ai
import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.ai.healJson
import com.ianhuntisaak.defs.core.ai.userMessage
import com.ianhuntisaak.defs.core.anki.AnkiEngine
import com.ianhuntisaak.defs.core.anki.NoteInfo
import com.ianhuntisaak.defs.core.cards.CardValidation
import com.ianhuntisaak.defs.core.cards.ModelJson
import com.ianhuntisaak.defs.core.cards.buildCardPreviews
import com.ianhuntisaak.defs.core.cards.parseModelJsonHealing
import com.ianhuntisaak.defs.core.cards.splitNotFound
import com.ianhuntisaak.defs.core.cards.validateCardResponses
import com.ianhuntisaak.defs.core.cost.MissingApiKeyError
import com.ianhuntisaak.defs.core.cost.Usage
import com.ianhuntisaak.defs.core.language.LanguageResolver
import com.ianhuntisaak.defs.core.prompts.ChatMode
import com.ianhuntisaak.defs.core.prompts.PromptBuilder
import com.ianhuntisaak.defs.core.prompts.PromptSelection
import com.ianhuntisaak.defs.core.prompts.selectPrompt
import com.ianhuntisaak.defs.core.server.ServerEvent
import com.ianhuntisaak.defs.core.server.TokenUsage
import com.ianhuntisaak.defs.core.settings.SettingsService
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.emitAll
import kotlinx.coroutines.flow.flow
import kotlinx.serialization.Serializable

/** What `POST /api/chat/stream` reads; the client's `ChatStreamRequest`. */
@Serializable
class ChatStreamRequest(
    val newMessage: String = "",
    val deck: String? = null,
    val highlightedWords: List<String> = emptyList(),
    val userContext: String? = null,
    /** `english-to-target` asks for the other direction; anything else is the default. */
    val mode: String? = null,
    /** A registry model for this request only. */
    val model: String? = null,
) {
    val englishToTarget: Boolean get() = mode == ENGLISH_TO_TARGET
}

private const val ENGLISH_TO_TARGET = "english-to-target"

/** The failure of a paid call that the stream reports as an `error` event, or its result. */
private sealed interface Attempt<out T> {
    class Ok<T>(val value: T) : Attempt<T>
    class Failed(val message: String) : Attempt<Nothing>
}

private suspend inline fun <T> attempt(call: () -> T): Attempt<T> =
    try {
        Attempt.Ok(call())
    } catch (e: AiRequestException) {
        Attempt.Failed(e.userMessage())
    } catch (e: MissingApiKeyError) {
        Attempt.Failed(e.message.orEmpty())
    }

private const val PARSE_FAILURE = "Failed to parse AI response as JSON"

/** At most this many Anki lookups run at once (`check_words_parallel`'s pool size). */
private const val MAX_PARALLEL_LOOKUPS = 4

/**
 * The chat stream: one message in, usage, cards (or a translation) and `done` out. Matches
 * `routes/chat.stream`. The one paid call is the model's reply to the message; a malformed JSON
 * reply costs at most one more (the repair), and nothing else here spends, loops or retries.
 * Safe to share between requests.
 */
class ChatStream(
    private val ai: Ai,
    private val prompts: PromptBuilder,
    private val languages: LanguageResolver,
    private val settings: SettingsService,
    private val anki: AnkiEngine,
) {
    constructor(backend: Backend) : this(backend.ai, backend.prompts, backend.languages, backend.settings, backend.anki)

    /** The events answering [request]; cold, so each collection is one request. */
    fun events(request: ChatStreamRequest): Flow<ServerEvent> = flow {
        val current = settings.settings()
        val languageSettings = current.languageSettings
        val deck = request.deck?.takeIf { it.isNotEmpty() } ?: languageSettings.chatDeck()
        val language = languages.forDeck(deck, languageSettings)
        val selection = prompts.selectPrompt(
            prompts.systemPrompts(language, current.showTransliteration),
            request.newMessage,
            request.highlightedWords,
            request.userContext,
            request.englishToTarget,
        )
        if (selection.mode == ChatMode.SentenceTranslate) {
            emitAll(translation(selection, request.model))
        } else {
            emitAll(cards(selection, request, deck))
        }
    }

    private fun translation(selection: PromptSelection, model: String?): Flow<ServerEvent> = flow {
        when (val reply = attempt { ai.textCompletion(selection.systemPrompt, selection.userMessage, model = model) }) {
            is Attempt.Failed -> emit(ServerEvent.Error(reply.message))
            is Attempt.Ok -> {
                emit(usageEvent(reply.value.usage))
                emit(ServerEvent.Text(reply.value.text))
            }
        }
        emit(ServerEvent.Done())
    }

    private fun cards(selection: PromptSelection, request: ChatStreamRequest, deck: String): Flow<ServerEvent> = flow {
        val englishToTarget = selection.mode == ChatMode.EnglishToTarget || selection.mode == ChatMode.EnglishToTargetFocused
        val inputs = request.highlightedWords.ifEmpty { listOf(selection.userMessage) }
        // Free, and before the paid call so a vanished client never reaches it.
        val checked = if (englishToTarget) emptyMap() else anki.searchWords(inputs, deck)

        val reply = when (val first = attempt { ai.jsonCompletion(selection.systemPrompt, selection.userMessage, model = request.model) }) {
            is Attempt.Failed -> return@flow emitFailure(first.message)
            is Attempt.Ok -> first.value
        }
        emit(usageEvent(reply.usage))

        var healUsage: Usage? = null
        val parsed = when (
            val healed = attempt {
                parseModelJsonHealing(reply.text) { malformed -> ai.healJson(malformed).also { healUsage = it.usage }.text }
            }
        ) {
            is Attempt.Failed -> return@flow emitFailure(healed.message)
            is Attempt.Ok -> healed.value
        }
        healUsage?.let { emit(usageEvent(it)) }

        val validated = (parsed as? ModelJson.Valid)?.let { validateCardResponses(it.value) }
        val found = (validated as? CardValidation.Valid)?.cards ?: return@flow emitFailure(PARSE_FAILURE)

        val (cards, notices) = found.splitNotFound(inputs, englishInput = englishToTarget)
        notices.forEach { emit(ServerEvent.NotFound(it)) }
        val lemmatized = cards.map { it.word }.filter { it.isNotEmpty() && it !in checked }
        val existing = checked + anki.searchWords(lemmatized, deck)
        buildCardPreviews(cards, existing).forEach { emit(ServerEvent.Card(it)) }
        emit(ServerEvent.Done())
    }
}

private suspend fun kotlinx.coroutines.flow.FlowCollector<ServerEvent>.emitFailure(message: String) {
    emit(ServerEvent.Error(message))
    emit(ServerEvent.Done())
}

private fun usageEvent(usage: Usage) = ServerEvent.Usage(TokenUsage.of(usage))

/** The notes already in [deck]'s language for each word, looked up [MAX_PARALLEL_LOOKUPS] at a time. Free. */
private suspend fun AnkiEngine.searchWords(words: List<String>, deck: String): Map<String, NoteInfo?> = coroutineScope {
    val lookups = Dispatchers.IO.limitedParallelism(MAX_PARALLEL_LOOKUPS)
    words.distinct().map { word -> async(lookups) { word to searchWord(word, deck) } }.awaitAll().toMap()
}
