package com.ianhuntisaak.defs.core.cards

import com.ianhuntisaak.defs.core.ai.Ai
import com.ianhuntisaak.defs.core.ai.cardsFromReply
import com.ianhuntisaak.defs.core.anki.AnkiEngine
import com.ianhuntisaak.defs.core.anki.searchWords
import com.ianhuntisaak.defs.core.cost.Plan
import com.ianhuntisaak.defs.core.cost.Usage
import com.ianhuntisaak.defs.core.prompts.PromptBuilder
import com.ianhuntisaak.defs.core.prompts.WordDefinition
import com.ianhuntisaak.defs.core.prompts.photoGenerate
import com.ianhuntisaak.defs.core.server.ServerEvent
import com.ianhuntisaak.defs.core.server.TokenUsage
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import kotlinx.coroutines.flow.FlowCollector

/** What one card-making job needs besides its input: the [plan] its calls carry, and where and in what language the cards go. */
class CardRun(
    val plan: Plan,
    val deck: String,
    val language: LanguageDefinition,
    val transliteration: Boolean,
    /** Tags the previews carry; none leaves them out. */
    val tags: List<String> = emptyList(),
)

/**
 * The card steps of a streaming job (photo cards, PDF extraction): a paid JSON call, its reply read
 * as cards, and previews checked against Anki (free). Every call carries the run's plan, streams its
 * usage into the caller's flow, and is made once; a malformed reply costs the one repair.
 */
class CardStream(
    private val ai: Ai,
    private val prompts: PromptBuilder,
    private val anki: AnkiEngine,
    private val lookupParallelism: Int,
) {
    /** One JSON completion under the run's plan; its usage is streamed. */
    suspend fun jsonCall(out: FlowCollector<ServerEvent>, run: CardRun, system: String, user: String): String {
        val reply = ai.jsonCompletion(system, user, plan = run.plan)
        out.emit(usageEvent(reply.usage))
        return reply.text
    }

    /** The cards of [raw], or why there are none. A repair streams its usage. */
    suspend fun cardsFrom(out: FlowCollector<ServerEvent>, run: CardRun, raw: String): CardValidation {
        val reply = ai.cardsFromReply(raw, run.plan)
        reply.healUsage?.let { out.emit(usageEvent(it)) }
        return reply.result
    }

    /** Checks [cards] against Anki and streams a preview of each, carrying the run's tags. */
    suspend fun previews(out: FlowCollector<ServerEvent>, run: CardRun, cards: List<ValidatedCard>) {
        val existing = anki.searchWords(cards.map { it.word }.filter { it.isNotEmpty() }, run.deck, lookupParallelism)
        buildCardPreviews(cards, existing).forEach { preview ->
            out.emit(ServerEvent.Card(if (run.tags.isEmpty()) preview else preview.copy(tags = run.tags)))
        }
    }

    /**
     * Cards for one batch of word and definition pairs: one call, previewed with the pairs' own
     * definitions. Null when previewed, else why the reply gave no cards (nothing is previewed then).
     */
    suspend fun fromPairs(out: FlowCollector<ServerEvent>, run: CardRun, batch: List<WordDefinition>): CardValidation.Rejected? {
        val prompt = prompts.photoGenerate(batch, run.language, run.transliteration)
        return when (val cards = cardsFrom(out, run, jsonCall(out, run, prompt.system, prompt.user))) {
            is CardValidation.Rejected -> cards
            is CardValidation.Valid -> {
                previews(out, run, cards.cards.withTextbookDefinitions(batch.map { TextbookPair(it.word, it.definition) }))
                null
            }
        }
    }
}

private fun usageEvent(usage: Usage) = ServerEvent.Usage(TokenUsage.of(usage))
