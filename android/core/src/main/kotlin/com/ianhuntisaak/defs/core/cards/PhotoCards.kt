package com.ianhuntisaak.defs.core.cards

import com.ianhuntisaak.defs.core.Backend
import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.cost.AiCircuit
import com.ianhuntisaak.defs.core.cost.MissingApiKeyError
import com.ianhuntisaak.defs.core.cost.padded
import com.ianhuntisaak.defs.core.language.LanguageResolver
import com.ianhuntisaak.defs.core.prompts.WordDefinition
import com.ianhuntisaak.defs.core.server.ServerEvent
import com.ianhuntisaak.defs.core.settings.SettingsService
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow

/** The calls [pairCount] pairs take: one per chunk of [chunkSize] pairs. */
fun generateCalls(pairCount: Int, chunkSize: Int): Int = (pairCount + chunkSize - 1) / chunkSize

/**
 * Cards for the word and definition pairs read from a photo (`POST /api/photo/generate`): one call
 * per chunk of pairs, in order, under one declared work plan, streaming usage, card previews and
 * `done`. Matches `routes/photo.generate`.
 *
 * The job is admitted whole by the plan (`padded(calls)`, the repair allowance included) or refused
 * before its first call; every call carries the plan and nothing retries. A chunk whose call fails
 * or whose reply gives no cards is reported as an `error` event naming its words, and the next chunk
 * still runs; a missing API key stops the job. A vanished client cancels the flow before the next call.
 */
class PhotoCards(
    private val languages: LanguageResolver,
    private val settings: SettingsService,
    private val circuit: AiCircuit,
    private val stream: CardStream,
    private val chunkSize: Int,
) {
    constructor(backend: Backend) : this(
        backend.languages,
        backend.settings,
        backend.circuit,
        CardStream(backend.ai, backend.prompts, backend.anki, backend.shared.limits.chat.maxParallelLookups),
        backend.shared.limits.photo.generateChunkSize,
    )

    /** The events of generating cards for [pairs] into [deck] (the chat deck when null or empty); cold, so each collection is one run. */
    fun events(deck: String?, pairs: List<WordDefinition>): Flow<ServerEvent> = flow {
        try {
            val current = settings.settings()
            val (targetDeck, language) = languages.forRequestDeck(deck, current.languageSettings)
            val chunks = pairs.chunked(chunkSize)
            circuit.workPlan(padded(chunks.size), "Generating cards") { plan ->
                val run = CardRun(plan, targetDeck, language, current.showTransliteration)
                for (chunk in chunks) {
                    val failed = try {
                        stream.fromPairs(this@flow, run, chunk) != null
                    } catch (_: AiRequestException) {
                        true
                    }
                    if (failed) emit(ServerEvent.Error("Failed to generate cards for: ${chunk.joinToString(", ") { it.word }}"))
                }
            }
            emit(ServerEvent.Done())
        } catch (e: MissingApiKeyError) {
            emit(ServerEvent.Error(e.message.orEmpty()))
        }
    }
}
