package com.ianhuntisaak.defs.core.server.routes

import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.ai.MalformedLemmaReply
import com.ianhuntisaak.defs.core.ai.userMessage
import com.ianhuntisaak.defs.core.anki.AnkiUnavailable
import com.ianhuntisaak.defs.core.anki.DeckIndexer
import com.ianhuntisaak.defs.core.anki.WordCache
import com.ianhuntisaak.defs.core.anki.normalizeWord
import com.ianhuntisaak.defs.core.cost.MissingApiKeyError
import com.ianhuntisaak.defs.core.language.LanguageResolver
import com.ianhuntisaak.defs.core.language.languageRootDecks
import com.ianhuntisaak.defs.core.prompts.LemmaForm
import com.ianhuntisaak.defs.core.reader.IndexApproval
import com.ianhuntisaak.defs.core.reader.LemmaIndex
import com.ianhuntisaak.defs.core.reader.Matcher
import com.ianhuntisaak.defs.core.reader.PassageTooLarge
import com.ianhuntisaak.defs.core.reader.StoryNewWord
import com.ianhuntisaak.defs.core.reader.classify
import com.ianhuntisaak.defs.core.reader.newWords
import com.ianhuntisaak.defs.core.server.CacheCheck
import com.ianhuntisaak.defs.core.server.Comprehensibility
import com.ianhuntisaak.defs.core.server.ServerEvent
import com.ianhuntisaak.defs.core.server.TokenUsage
import com.ianhuntisaak.defs.core.server.frame
import com.ianhuntisaak.defs.core.server.receiveJsonObject
import com.ianhuntisaak.defs.core.server.respondEventStream
import com.ianhuntisaak.defs.core.settings.SettingsService
import com.ianhuntisaak.defs.core.text.stringOrNull
import io.ktor.http.ContentType
import io.ktor.http.HttpStatusCode
import io.ktor.server.response.respondText
import io.ktor.server.routing.Route
import io.ktor.server.routing.post
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.FlowCollector
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.flowOn
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/** What `POST /api/anki/comprehensibility` reads (the client's `ComprehensibilityRequest`), cleaned as Python cleans it. */
class ComprehensibilityRequest(
    val forms: List<LemmaForm>,
    val deck: String?,
    /** The user approved the call count a deck index build reported earlier. */
    val confirmIndexBuild: Boolean,
    /** The user's Retry after a failure: lifts only the failure backoff, never the size gate. */
    val retryIndexBuild: Boolean,
    /** A story's glosses, attached to the new words of the answer. */
    val glosses: List<StoryNewWord>,
) {
    companion object {
        /**
         * Reads [body] leniently: a form needs a non-empty string `surface` (a sentence that is not a
         * string reads as none), a gloss needs string `word` and `gloss`; anything else is skipped.
         * At most [maxGlosses] glosses are kept. The flags count only when exactly `true`.
         */
        fun of(body: JsonObject, maxGlosses: Int) = ComprehensibilityRequest(
            forms = body.objects("forms").mapNotNull { entry ->
                val surface = entry["surface"].stringOrNull()?.takeIf { it.isNotEmpty() } ?: return@mapNotNull null
                LemmaForm(surface, entry["sentence"].stringOrNull().orEmpty())
            },
            deck = body["deck"].stringOrNull(),
            confirmIndexBuild = body["confirmIndexBuild"] == JsonPrimitive(true),
            retryIndexBuild = body["retryIndexBuild"] == JsonPrimitive(true),
            glosses = body.objects("glosses").mapNotNull { entry ->
                val word = entry["word"].stringOrNull() ?: return@mapNotNull null
                val gloss = entry["gloss"].stringOrNull() ?: return@mapNotNull null
                StoryNewWord(word, gloss)
            }.take(maxGlosses),
        )

        private fun JsonObject.objects(key: String): List<JsonObject> =
            (get(key) as? JsonArray).orEmpty().filterIsInstance<JsonObject>()
    }
}

/**
 * Which words of a passage the learner knows: a free first pass over the studied set, the suffix
 * rules and the language's lemma cache (`cache_check`), then at most one lemmatize job for the
 * words never seen before, and the answer (`done`). Matches `routes/anki.comprehensibility`.
 *
 * Paid work, all through [LemmaIndex]: the lemmatize job for unseen passage words, and the deck's
 * opt-in index build (`aiDeckLemmatization`), which this route alone may start and which waits for
 * the user's confirmation above `confirmAboveCalls` calls. Nothing here loops or retries; a
 * vanished client cancels the flow before the next call.
 */
class ComprehensibilityCheck(
    private val settings: SettingsService,
    private val languages: LanguageResolver,
    private val wordCache: WordCache,
    private val lemmaIndex: LemmaIndex,
) {
    constructor(backend: Backend) : this(backend.settings, backend.languages, backend.anki.wordCache, backend.lemmaIndex)

    /** The events answering [request]; cold, so each collection is one request. */
    fun events(request: ComprehensibilityRequest): Flow<ServerEvent> = flow {
        try {
            check(request)
        } catch (e: AiRequestException) {
            emit(ServerEvent.Error(e.userMessage()))
        } catch (e: MissingApiKeyError) {
            emit(ServerEvent.Error(e.message.orEmpty()))
        } catch (e: PassageTooLarge) {
            emit(ServerEvent.Error(e.message.orEmpty()))
        } catch (e: MalformedLemmaReply) {
            emit(ServerEvent.Error(e.message.orEmpty()))
        } catch (e: AnkiUnavailable) {
            emit(ServerEvent.Error(e.message.orEmpty()))
        }
    }.flowOn(Dispatchers.IO) // the word cache reads Anki through a blocking transport

    private suspend fun FlowCollector<ServerEvent>.check(request: ComprehensibilityRequest) {
        val current = settings.settings()
        val languageSettings = current.languageSettings
        val (deck, language) = languages.forRequestDeck(request.deck, languageSettings)
        val approved = request.confirmIndexBuild || request.retryIndexBuild

        val indexer = DeckIndexer { root, headwords, deckLanguage ->
            lemmaIndex.buildDeckIndex(root, headwords, deckLanguage, IndexApproval(request.confirmIndexBuild, request.retryIndexBuild))
        }.takeIf { current.aiDeckLemmatization }
        try {
            wordCache.refresh(deck, languageSettings, force = approved, indexer = indexer)
        } catch (_: AnkiUnavailable) {
            // Anki is unreachable: check against the words cached before.
        }
        val roots = languageSettings.languageRootDecks(deck)
        val indexStatus = roots.map(lemmaIndex::status)

        val matcher = Matcher(wordCache.studiedWords(deck, languageSettings, force = approved), language)
        // A deck word that is not studied is new as it stands: it needs no lemmatize call.
        val deckWords = wordCache.cachedWords(deck, languageSettings).mapTo(HashSet(), ::normalizeWord)
        val cached = lemmaIndex.read(language)
        val bySurface = LinkedHashMap<String, LemmaForm>().apply { request.forms.forEach { put(it.surface, it) } }
        val first = classify(
            bySurface.keys,
            matcher,
            lemmaFor = { surface -> cached.lemma(surface) ?: surface.takeIf { normalizeWord(it) in deckWords } },
            isName = cached::isName,
        )

        val total = request.forms.size
        emit(
            ServerEvent.CacheChecked(
                CacheCheck(
                    total = total,
                    cacheKnown = total - first.pending.size,
                    needingAi = first.pending.size,
                    lemmaIndexDegraded = indexStatus.any { it.degraded },
                    indexBuildCalls = indexStatus.sumOf { it.pendingCalls }.takeIf { it > 0 },
                ),
            ),
        )

        val known = LinkedHashMap(first.known)
        val unknown = LinkedHashMap(first.unknown)
        val names = first.names.toMutableList()
        var usage: TokenUsage? = null
        if (first.pending.isNotEmpty()) {
            val lemmatized = lemmaIndex.lemmatize(first.pending.map(bySurface::getValue), language)
            // Read again: the call may have flagged names.
            val after = lemmaIndex.read(language)
            val resolved = classify(first.pending, matcher, lemmatized.lemmas::get, after::isName)
            known += resolved.known
            unknown += resolved.unknown
            names += resolved.names
            usage = lemmatized.usage?.let(TokenUsage::of)
        }

        val unknownSurfaces = bySurface.keys.filter { it in unknown }
        val lemmas = known + unknown
        emit(
            ServerEvent.Done(
                Comprehensibility(
                    total = total - names.size,
                    knownCount = total - names.size - unknownSurfaces.size,
                    unknownSurfaces = unknownSurfaces,
                    nameSurfaces = bySurface.keys.filter { it in names },
                    newWords = newWords(unknownSurfaces, lemmas, request.glosses),
                    lemmas = lemmas,
                    usage = usage,
                ),
            ),
        )
    }
}

/** `POST /api/anki/comprehensibility`: the [ComprehensibilityCheck] stream, or a 400 event for a request without forms or with too many. */
fun Route.comprehensibilityRoutes(backend: Backend) {
    val maxForms = backend.shared.limits.input.comprehensibilityForms
    val streamLimits = backend.shared.limits.stream
    val check = ComprehensibilityCheck(backend)

    post("/api/anki/comprehensibility") {
        val request = ComprehensibilityRequest.of(call.receiveJsonObject(emptyIsObject = true), maxGlosses = maxForms)
        val refusal = when {
            request.forms.isEmpty() -> "forms (non-empty list) is required"
            request.forms.size > maxForms -> "too many forms (got ${request.forms.size}, max $maxForms)"
            else -> null
        }
        if (refusal != null) {
            call.respondText(ServerEvent.Error(refusal).frame(), ContentType.Text.EventStream, HttpStatusCode.BadRequest)
        } else {
            call.respondEventStream(streamLimits, check.events(request))
        }
    }
}
