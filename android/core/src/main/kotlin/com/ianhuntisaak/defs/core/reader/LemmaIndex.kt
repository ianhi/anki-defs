package com.ianhuntisaak.defs.core.reader

import com.ianhuntisaak.defs.core.ai.Ai
import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.ai.LemmatizedBatch
import com.ianhuntisaak.defs.core.ai.MalformedLemmaReply
import com.ianhuntisaak.defs.core.ai.lemmatizeBatch
import com.ianhuntisaak.defs.core.anki.normalizeWord
import com.ianhuntisaak.defs.core.cost.AiBreakerLimits
import com.ianhuntisaak.defs.core.cost.AiCircuit
import com.ianhuntisaak.defs.core.cost.MissingApiKeyError
import com.ianhuntisaak.defs.core.cost.Plan
import com.ianhuntisaak.defs.core.cost.Usage
import com.ianhuntisaak.defs.core.cost.UsageAccumulator
import com.ianhuntisaak.defs.core.cost.padded
import com.ianhuntisaak.defs.core.db.LanguageLexicon
import com.ianhuntisaak.defs.core.prompts.LemmaForm
import com.ianhuntisaak.defs.core.prompts.PromptBuilder
import com.ianhuntisaak.defs.core.shared.LanguageDefinition
import com.ianhuntisaak.defs.core.shared.LemmaIndexLimits
import com.ianhuntisaak.defs.core.text.CodePointOrder
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import java.util.Locale
import java.util.concurrent.ConcurrentHashMap
import kotlin.time.Clock
import kotlin.time.Instant

/**
 * The persisted dictionary form of a surface, per language code. A read is free: it never
 * lemmatizes, so a caller that holds this cannot cause a paid call. Implemented by [LanguageLexicon].
 */
interface CachedLemmas {
    /** The cached dictionary form of [surface] in [languageCode], or null when it was never lemmatized. Matches `lemma_index.cached_lemma`. */
    suspend fun lemma(languageCode: String, surface: String): String?

    /** Every cached surface (in [normalizeWord] form) to dictionary form of [languageCode]. */
    suspend fun lemmas(languageCode: String): Map<String, String>
}

/** The cached lemmas of [surfaces] (those never lemmatized are skipped), normalized. Matches `lemma_index.lemmas_of`. */
fun Map<String, String>.lemmasOf(surfaces: Iterable<String>): Set<String> =
    surfaces.mapNotNullTo(mutableSetOf()) { get(normalizeWord(it))?.let(::normalizeWord) }

/** One language's lemma cache and names, read once for a request. Lookups normalize as the store does. */
class LanguageLemmas(private val lemmas: Map<String, String>, private val names: Set<String>) {
    /** The cached dictionary form of [surface], or null when it was never lemmatized. */
    fun lemma(surface: String): String? = lemmas[normalizeWord(surface)]

    /** Whether [surface] is a name or a word the user marked as not to learn: never new. Matches `lemma_index.is_name`. */
    fun isName(surface: String): Boolean = normalizeWord(surface) in names
}

/** A passage needs more lemmatize calls than one tap may make without confirmation; nothing was called. */
class PassageTooLarge(message: String) : Exception(message)

/** What the user approved for a deck's index build: its reported call count ([confirmed]), or a Retry after a failure ([retry]). */
data class IndexApproval(val confirmed: Boolean, val retry: Boolean)

/** A deck's index build as the comprehensibility route reports it. */
data class DeckIndexStatus(
    /** The last build was incomplete, skipped, or waits for confirmation. */
    val degraded: Boolean,
    /** Calls a skipped build waits for the user to confirm; 0 when none. */
    val pendingCalls: Int,
)

/**
 * The language lemma cache ([LanguageLexicon], keyed by language code and normalized surface) and
 * the paid paths that fill it. Every lemmatize reads the cache first, so a surface is paid for at
 * most once per language. Matches `lemma_index.py`.
 *
 * - [lemmatize]: the words of a passage (the comprehensibility route). Only misses are sent.
 * - [buildDeckIndex]: the opt-in deck side, lemmatizing a deck's headwords so a deck that stores
 *   inflected headwords still matches a passage lemma.
 *
 * Cost safety: calls go through [Ai] (the gateway: breaker, usage) and are never retried. Several
 * chunks run under one declared work plan, at most `bulkWorkers` at a time; a job above
 * `confirmAboveCalls` calls is refused ([PassageTooLarge]) or waits for the user's confirmation
 * (the deck build) before any call. A deck whose build failed is not built again automatically for
 * `failureBackoff`. Each chunk's result is stored as it lands, so a failure loses only its chunk.
 * Thread-safe: the per-deck state is a concurrent map; builds of one deck are serialized by the
 * word cache's refresh lock.
 */
class LemmaIndex(
    private val lexicon: LanguageLexicon,
    private val ai: Ai,
    private val prompts: PromptBuilder,
    private val circuit: AiCircuit,
    private val breaker: AiBreakerLimits,
    private val limits: LemmaIndexLimits,
    private val clock: Clock,
) {
    private class DeckState(val degraded: Boolean = false, val pendingCalls: Int = 0, val failedAt: Instant? = null)

    private val decks = ConcurrentHashMap<String, DeckState>()

    /** [language]'s cached lemmas and names. Free. */
    suspend fun read(language: LanguageDefinition): LanguageLemmas =
        LanguageLemmas(lexicon.lemmas(language.code), lexicon.names(language.code))

    fun status(rootDeck: String): DeckIndexStatus =
        decks[rootDeck].let { DeckIndexStatus(it?.degraded ?: false, it?.pendingCalls ?: 0) }

    /**
     * The dictionary form of every surface of [forms], paying only for surfaces never lemmatized
     * in [language], with the summed usage (null when the cache covered everything). Throws
     * [PassageTooLarge] before any call when the misses need more than `confirmAboveCalls` calls,
     * and the first chunk's failure after every chunk has finished (the others are stored).
     * Matches `lemma_index.lemmatize`.
     */
    suspend fun lemmatize(forms: List<LemmaForm>, language: LanguageDefinition): PassageLemmas {
        val cached = lexicon.lemmas(language.code)
        val misses = forms.filter { it.surface.isNotEmpty() && normalizeWord(it.surface) !in cached }
            .distinctBy { normalizeWord(it.surface) }
        val chunks = misses.chunked(limits.chunkSurfaces)
        if (chunks.size > breaker.confirmAboveCalls) {
            val most = breaker.confirmAboveCalls * limits.chunkSurfaces
            throw PassageTooLarge(
                "This text has ${grouped(misses.size)} words not seen before; one check handles up to " +
                    "${grouped(most)}. Split it into shorter parts.",
            )
        }
        val run = when (chunks.size) {
            0 -> ChunkRun(usage = null, failures = emptyList())
            1 -> lemmatizeChunks(chunks, language, plan = null)
            else -> circuit.workPlan(padded(chunks.size), "Lemmatizing a passage") { lemmatizeChunks(chunks, language, it) }
        }
        run.failures.firstOrNull()?.let { throw it }
        val all = lexicon.lemmas(language.code)
        val lemmas = forms.mapNotNull { form -> all[normalizeWord(form.surface)]?.let { form.surface to it } }.toMap()
        return PassageLemmas(lemmas, run.usage)
    }

    /**
     * Lemmatizes the [headwords] of [rootDeck] that [language]'s cache lacks. A build of more than
     * `confirmAboveCalls` calls starts only when [approval] confirms it: otherwise the deck is
     * degraded and its call count left in [status]. After a failed or partial build the deck is not
     * built again for `failureBackoff` unless the user confirms or retries. A tripped breaker or a
     * cancellation propagates. Matches `lemma_index.lemmatize_new_surfaces`.
     */
    suspend fun buildDeckIndex(rootDeck: String, headwords: Set<String>, language: LanguageDefinition, approval: IndexApproval) {
        val cached = lexicon.lemmas(language.code)
        val new = headwords.filter { normalizeWord(it) !in cached }.sortedWith(CodePointOrder)
        if (new.isEmpty()) {
            decks.compute(rootDeck) { _, old -> DeckState(failedAt = old?.failedAt) }
            return
        }
        val chunks = new.map { LemmaForm(it) }.chunked(limits.chunkSurfaces)
        if (chunks.size > breaker.confirmAboveCalls && !approval.confirmed) {
            decks.compute(rootDeck) { _, old -> DeckState(degraded = true, pendingCalls = chunks.size, failedAt = old?.failedAt) }
            return
        }
        val failedAt = decks[rootDeck]?.failedAt
        if (!approval.confirmed && !approval.retry && failedAt != null && clock.now() - failedAt < limits.failureBackoff) {
            decks[rootDeck] = DeckState(degraded = true, failedAt = failedAt)
            return
        }
        val run = circuit.workPlan(padded(chunks.size), "Indexing deck $rootDeck") { lemmatizeChunks(chunks, language, it) }
        decks[rootDeck] = if (run.failures.isEmpty()) DeckState() else DeckState(degraded = true, failedAt = clock.now())
    }

    /** What [lemmatizeChunks] did: the summed usage of the chunks that landed and each failed chunk's error. */
    private class ChunkRun(val usage: Usage?, val failures: List<Exception>)

    /**
     * Lemmatizes [chunks], at most `bulkWorkers` at a time, storing each result as it lands. A
     * provider failure, a missing key or a malformed reply fails only its chunk; a tripped breaker
     * or a cancellation ends them all.
     */
    private suspend fun lemmatizeChunks(chunks: List<List<LemmaForm>>, language: LanguageDefinition, plan: Plan?): ChunkRun {
        val workers = Semaphore(breaker.bulkWorkers)
        val usage = UsageAccumulator()
        val failures = coroutineScope {
            chunks.map { chunk ->
                async {
                    workers.withPermit {
                        try {
                            val batch = ai.lemmatizeBatch(prompts.lemmatizeBatch(chunk, language), chunk, plan)
                            store(language.code, batch)
                            usage.add(batch.usage)
                            null
                        } catch (e: AiRequestException) {
                            e
                        } catch (e: MissingApiKeyError) {
                            e
                        } catch (e: MalformedLemmaReply) {
                            e
                        }
                    }
                }
            }.awaitAll().filterNotNull()
        }
        return ChunkRun(usage.total(), failures)
    }

    private suspend fun store(languageCode: String, batch: LemmatizedBatch) {
        lexicon.addNames(languageCode, batch.names.map(::normalizeWord).filter { it.isNotEmpty() })
        lexicon.addLemmas(
            languageCode,
            batch.lemmas.entries.filter { (surface, lemma) -> surface.isNotEmpty() && lemma.isNotEmpty() }
                .associate { (surface, lemma) -> normalizeWord(surface) to lemma },
        )
    }
}

/** [n] with comma thousands separators, with `,` between thousands, whatever the device's locale. */
private fun grouped(n: Int): String = String.format(Locale.ROOT, "%,d", n)

/** The dictionary form of each passage surface that has one, and what the calls for them cost (null when none was made). */
class PassageLemmas(val lemmas: Map<String, String>, val usage: Usage?)
