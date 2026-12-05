package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.text.stringOrNull
import kotlinx.serialization.json.JsonDecoder
import kotlinx.serialization.encoding.Encoder
import kotlinx.serialization.encoding.Decoder
import kotlinx.serialization.descriptors.SerialDescriptor
import kotlinx.serialization.descriptors.PrimitiveSerialDescriptor
import kotlinx.serialization.descriptors.PrimitiveKind
import kotlinx.serialization.SerializationException
import kotlinx.serialization.KSerializer
import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.ai.Ai
import com.ianhuntisaak.defs.core.ai.healJson
import com.ianhuntisaak.defs.core.anki.AnkiEngine
import com.ianhuntisaak.defs.core.anki.NoteInfo
import com.ianhuntisaak.defs.core.cards.CardValidation
import com.ianhuntisaak.defs.core.cards.ModelJson
import com.ianhuntisaak.defs.core.cards.buildCardPreviews
import com.ianhuntisaak.defs.core.cards.parseModelJsonHealing
import com.ianhuntisaak.defs.core.cards.splitNotFound
import com.ianhuntisaak.defs.core.cards.validateCardResponses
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
import kotlinx.coroutines.flow.FlowCollector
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
    /** `english-to-target` asks for the other direction; any other mode is the default. */
    @Serializable(with = LenientChatMode::class) val mode: ChatMode? = null,
    /** A registry model for this request only. */
    val model: String? = null,
)

/** A `mode` this build does not know reads as none, the default (Python passes any string through and treats unknown ones as the default). */
internal object LenientChatMode : KSerializer<ChatMode?> {
    override val descriptor: SerialDescriptor = PrimitiveSerialDescriptor("ChatMode", PrimitiveKind.STRING)

    override fun deserialize(decoder: Decoder): ChatMode? {
        val wire = (decoder as JsonDecoder).decodeJsonElement().stringOrNull()
        return ChatMode.entries.firstOrNull { it.wire == wire }
    }

    override fun serialize(encoder: Encoder, value: ChatMode?) = throw SerializationException("requests are only read")
}

private const val PARSE_FAILURE = "Failed to parse AI response as JSON"

/** At most this many Anki lookups run at once (`check_words_parallel`'s pool size). */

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
        val (deck, language) = languages.forRequestDeck(request.deck, current.languageSettings)
        val selection = prompts.selectPrompt(
            prompts.systemPrompts(language, current.showTransliteration),
            request.newMessage,
            request.highlightedWords,
            request.userContext,
            englishToTarget = request.mode == ChatMode.EnglishToTarget,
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
        val englishToTarget = selection.mode.isEnglishToTarget
        val inputs = request.highlightedWords.ifEmpty { listOf(selection.userMessage) }
        // Free, and before the paid call so a vanished client never reaches it.
        val checked = if (englishToTarget) emptyMap() else anki.searchWords(inputs, deck, prompts.chat.maxParallelLookups)

        val reply = when (val first = attempt { ai.jsonCompletion(selection.systemPrompt, selection.userMessage, model = request.model) }) {
            is Attempt.Failed -> return@flow emitFailure(first.message)
            is Attempt.Ok -> first.value
        }
        emit(usageEvent(reply.usage))

        val healed = when (val result = attempt { parseModelJsonHealing(reply.text, ai::healJson) }) {
            is Attempt.Failed -> return@flow emitFailure(result.message)
            is Attempt.Ok -> result.value
        }
        healed.healUsage?.let { emit(usageEvent(it)) }

        val validated = (healed.parsed as? ModelJson.Valid)?.let { validateCardResponses(it.value) }
        val found = (validated as? CardValidation.Valid)?.cards ?: return@flow emitFailure(PARSE_FAILURE)

        val (cards, notices) = found.splitNotFound(inputs, englishInput = englishToTarget)
        notices.forEach { emit(ServerEvent.NotFound(it)) }
        val lemmatized = cards.map { it.word }.filter { it.isNotEmpty() && it !in checked }
        val existing = checked + anki.searchWords(lemmatized, deck, prompts.chat.maxParallelLookups)
        buildCardPreviews(cards, existing).forEach { emit(ServerEvent.Card(it)) }
        emit(ServerEvent.Done())
    }
}

private suspend fun FlowCollector<ServerEvent>.emitFailure(message: String) {
    emit(ServerEvent.Error(message))
    emit(ServerEvent.Done())
}

private fun usageEvent(usage: Usage) = ServerEvent.Usage(TokenUsage.of(usage))

/** The notes already in [deck]'s language for each word, looked up [parallelism] at a time. Free. */
private suspend fun AnkiEngine.searchWords(words: List<String>, deck: String, parallelism: Int): Map<String, NoteInfo?> = coroutineScope {
    val lookups = Dispatchers.IO.limitedParallelism(parallelism)
    words.distinct().map { word -> async(lookups) { word to searchWord(word, deck) } }.awaitAll().toMap()
}
