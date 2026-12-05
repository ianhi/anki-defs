package com.ianhuntisaak.defs.core.pdf

import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.ai.Ai
import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.ai.cardsFromReply
import com.ianhuntisaak.defs.core.ai.userMessage
import com.ianhuntisaak.defs.core.anki.AnkiEngine
import com.ianhuntisaak.defs.core.anki.searchWords
import com.ianhuntisaak.defs.core.cards.CardValidation
import com.ianhuntisaak.defs.core.cards.ModelJson
import com.ianhuntisaak.defs.core.cards.TextbookPair
import com.ianhuntisaak.defs.core.cards.ValidatedCard
import com.ianhuntisaak.defs.core.cards.buildCardPreviews
import com.ianhuntisaak.defs.core.cards.parseModelJson
import com.ianhuntisaak.defs.core.cards.withTextbookDefinitions
import com.ianhuntisaak.defs.core.cost.AiCircuit
import com.ianhuntisaak.defs.core.cost.MissingApiKeyError
import com.ianhuntisaak.defs.core.cost.Plan
import com.ianhuntisaak.defs.core.cost.Usage
import com.ianhuntisaak.defs.core.cost.padded
import com.ianhuntisaak.defs.core.language.LanguageResolver
import com.ianhuntisaak.defs.core.prompts.PromptBuilder
import com.ianhuntisaak.defs.core.prompts.WordDefinition
import com.ianhuntisaak.defs.core.prompts.pdfPassageExtract
import com.ianhuntisaak.defs.core.prompts.pdfVocabExtract
import com.ianhuntisaak.defs.core.prompts.photoGenerate
import com.ianhuntisaak.defs.core.server.ServerEvent
import com.ianhuntisaak.defs.core.server.TokenUsage
import com.ianhuntisaak.defs.core.settings.SettingsService
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import com.ianhuntisaak.defs.core.shared.PdfLimits
import com.ianhuntisaak.defs.core.text.stringOrNull
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.FlowCollector
import kotlinx.coroutines.flow.flow
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject

/** One PDF extract, validated: the section to read, the glossary that goes with it and the tags for its cards. */
class ExtractJob(
    /** The primary section's `contentType`, as the client sent it. */
    val contentType: String,
    val primaryText: String,
    val glossaryText: String,
    val tags: List<String>,
    val deck: String?,
    /** [plannedCalls] for this job. */
    val plannedCalls: Int,
)

/**
 * The PDF extract job: a sequential run of paid calls under one declared work plan, streaming
 * usage, card previews and `done`. Matches `routes/pdf.extract`.
 *
 * Paid work: a vocab or glossary section is one pair-extraction call and then one card call per
 * batch of pairs; a passage is one card call per batch of glossary lines. A malformed card reply
 * costs one repair. The job is admitted whole by the plan (`padded(plannedCalls)`) or refused before
 * its first call, every call (repairs included) carries the plan, nothing retries, and a vanished
 * client cancels the flow before the next call.
 */
class PdfExtraction(
    private val ai: Ai,
    private val prompts: PromptBuilder,
    private val languages: LanguageResolver,
    private val settings: SettingsService,
    private val anki: AnkiEngine,
    private val circuit: AiCircuit,
    private val limits: PdfLimits,
    private val lookupParallelism: Int,
) {
    constructor(backend: Backend) : this(
        backend.ai,
        backend.prompts,
        backend.languages,
        backend.settings,
        backend.anki,
        backend.circuit,
        backend.shared.limits.pdf,
        backend.shared.limits.chat.maxParallelLookups,
    )

    /** What one run needs besides its job. */
    private class Run(
        val plan: Plan,
        val deck: String,
        val language: LanguageDefinition,
        val transliteration: Boolean,
        val tags: List<String>,
    )

    /** The events of [job]; cold, so each collection is one run. */
    fun events(job: ExtractJob): Flow<ServerEvent> = flow {
        try {
            extract(job)
        } catch (e: AiRequestException) {
            emit(ServerEvent.Error(e.userMessage()))
        } catch (e: MissingApiKeyError) {
            emit(ServerEvent.Error(e.message.orEmpty()))
        }
    }

    private suspend fun FlowCollector<ServerEvent>.extract(job: ExtractJob) {
        val current = settings.settings()
        val (deck, language) = languages.forRequestDeck(job.deck, current.languageSettings)
        val type = ExtractableType.fromWire(job.contentType)
        if (type == null) {
            emit(ServerEvent.Skipped("Skipped: contentType '${job.contentType}' not extractable"))
            emit(ServerEvent.Done())
            return
        }
        // Declared up front: admitted whole or refused before any call.
        val completed = circuit.workPlan(padded(job.plannedCalls), "PDF extraction") { plan ->
            val run = Run(plan, deck, language, current.showTransliteration, job.tags)
            when (type) {
                ExtractableType.Passage -> passage(run, job.primaryText, job.glossaryText)
                ExtractableType.Vocab, ExtractableType.Glossary -> vocab(run, job.primaryText)
            }
        }
        if (completed) emit(ServerEvent.Done())
    }

    /** Pairs from [sectionText], then cards in batches the card prompt can answer in full. False once an error was emitted. */
    private suspend fun FlowCollector<ServerEvent>.vocab(run: Run, sectionText: String): Boolean {
        val prompt = prompts.pdfVocabExtract(sectionText, run.language)
        val raw = jsonCall(run, prompt.system, prompt.user)
        val parsed = when (val json = parseModelJson(raw)) {
            is ModelJson.Malformed -> return failed(json.reason)
            is ModelJson.Valid -> json.value
        }
        val listed = (if (parsed is JsonObject) parsed["pairs"] else parsed) as? JsonArray
        val pairs = listed.orEmpty().mapNotNull { entry ->
            val pair = entry as? JsonObject ?: return@mapNotNull null
            val word = pair["word"].stringOrNull()?.takeIf { it.isNotEmpty() } ?: return@mapNotNull null
            WordDefinition(word, pair["definition"].stringOrNull().orEmpty())
        }
        for (batch in pairs.chunked(limits.batchLines)) {
            val cardPrompt = prompts.photoGenerate(batch, run.language, run.transliteration)
            val cards = cardsFrom(run, jsonCall(run, cardPrompt.system, cardPrompt.user)) ?: return false
            previews(run, cards.withTextbookDefinitions(batch.map { TextbookPair(it.word, it.definition) }))
        }
        return true
    }

    /**
     * Cards from [passageText] and its glossary: one call per batch of glossary lines, each given
     * the whole passage and its batch as non-blank lines. Without a glossary the prompt picks its
     * own words (one call).
     */
    private suspend fun FlowCollector<ServerEvent>.passage(run: Run, passageText: String, glossaryText: String): Boolean {
        val glossaries = contentLines(glossaryText).chunked(limits.batchLines).map { it.joinToString("\n") }.ifEmpty { listOf("") }
        for (glossary in glossaries) {
            val prompt = prompts.pdfPassageExtract(passageText, glossary, run.language, run.transliteration)
            val cards = cardsFrom(run, jsonCall(run, prompt.system, prompt.user)) ?: return false
            previews(run, cards)
        }
        return true
    }

    /** One JSON completion under the run's plan; its usage is streamed. */
    private suspend fun FlowCollector<ServerEvent>.jsonCall(run: Run, system: String, user: String): String {
        val reply = ai.jsonCompletion(system, user, plan = run.plan)
        emit(usageEvent(reply.usage))
        return reply.text
    }

    /** The cards of [raw], or null after emitting why there are none. A repair streams its usage. */
    private suspend fun FlowCollector<ServerEvent>.cardsFrom(run: Run, raw: String): List<ValidatedCard>? {
        val reply = ai.cardsFromReply(raw, run.plan)
        reply.healUsage?.let { emit(usageEvent(it)) }
        return when (val result = reply.result) {
            is CardValidation.Valid -> result.cards
            is CardValidation.Rejected -> {
                failed(result.reason)
                null
            }
        }
    }

    /** Checks [cards] against Anki (free) and streams a preview of each, carrying the job's tags. */
    private suspend fun FlowCollector<ServerEvent>.previews(run: Run, cards: List<ValidatedCard>) {
        val existing = anki.searchWords(cards.map { it.word }.filter { it.isNotEmpty() }, run.deck, lookupParallelism)
        buildCardPreviews(cards, existing).forEach { preview ->
            emit(ServerEvent.Card(if (run.tags.isEmpty()) preview else preview.copy(tags = run.tags)))
        }
    }

    private suspend fun FlowCollector<ServerEvent>.failed(message: String): Boolean {
        emit(ServerEvent.Error(message))
        return false
    }
}

private fun usageEvent(usage: Usage) = ServerEvent.Usage(TokenUsage.of(usage))
