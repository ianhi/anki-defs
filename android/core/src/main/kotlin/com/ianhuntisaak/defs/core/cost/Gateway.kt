package com.ianhuntisaak.defs.core.cost

import com.ianhuntisaak.defs.core.ai.AiRequestException
import com.ianhuntisaak.defs.core.ai.providers.CompletionProvider
import com.ianhuntisaak.defs.core.ai.providers.CompletionRequest
import com.ianhuntisaak.defs.core.ai.providers.OpenRouterProvider
import com.ianhuntisaak.defs.core.db.StorageError
import com.ianhuntisaak.defs.core.db.RecentUsage
import com.ianhuntisaak.defs.core.db.UsageEntry
import com.ianhuntisaak.defs.core.db.UsageLog
import com.ianhuntisaak.defs.core.shared.DefaultModelKind
import com.ianhuntisaak.defs.core.shared.ModelCapabilityError
import com.ianhuntisaak.defs.core.shared.AiLimits
import com.ianhuntisaak.defs.core.shared.ModelPrices
import com.ianhuntisaak.defs.core.shared.ModelRegistry
import com.ianhuntisaak.defs.core.text.codePointLength
import com.ianhuntisaak.defs.core.tts.GoogleVoice
import com.ianhuntisaak.defs.core.tts.SpeechRequest
import com.ianhuntisaak.defs.core.tts.TtsProviderId
import com.ianhuntisaak.defs.core.tts.providers.HttpSpeech
import com.ianhuntisaak.defs.core.tts.providers.SpeechTransport
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlin.time.Clock
import kotlin.time.Duration.Companion.seconds
import kotlin.time.Instant

/**
 * The only path to a paid provider: every AI completion goes through [call], so the cost guards
 * live in one place. Matches `services/gateway.py`. In this order, and none can be skipped:
 *
 * 1. The caller's coroutine is checked for cancellation; a cancelled one costs nothing.
 * 2. The model is resolved and checked against the registry ([ModelCapabilityError], a 400), and
 *    the API key must exist. Neither touches the breaker.
 * 3. The breaker is seeded once from the usage log, so a restart does not clear its hourly latch.
 * 4. [AiCircuit.recordAndCheck] runs before the provider is touched; a trip propagates unchanged.
 * 5. The provider call, then usage normalization and costing.
 * 6. The usage is recorded, exactly once per call that returned.
 *
 * Steps 5 and 6 run in [NonCancellable]: a request that has started runs to completion and is
 * recorded even when the caller goes away (cancelling it would not stop the billing, only lose the
 * row). A request that fails records nothing, since what it cost is unknown; it is never retried
 * here or anywhere else.
 *
 * [synthesizeSpeech] is the same path for a paid TTS clip, on the `tts` meter with the clip's
 * character count. Safe to share between coroutines. [onStorageError] hears about usage rows that could not be
 * written (the call's result is kept) and about a failed breaker seed (the breaker then seeds on
 * a later call).
 */
class Gateway(
    private val provider: CompletionProvider,
    private val config: AiConfig,
    private val models: ModelRegistry,
    private val prices: ModelPrices,
    private val circuit: AiCircuit,
    private val usageLog: UsageLog,
    limits: AiBreakerLimits,
    private val ai: AiLimits,
    private val clock: Clock,
    private val onStorageError: (StorageError) -> Unit = {},
    private val speech: SpeechTransport = SpeechTransport.None,
) {
    private val seedWindow = (limits.aiWindows + limits.ttsWindows).maxOf { it.seconds }.seconds
    private val seedLock = Mutex()
    private val priceRefreshLock = Mutex()
    private var lastPriceRefresh: Instant? = null

    /** Runs one metered completion; [plan] attributes it to a declared bulk job, else it is storm-metered. */
    suspend fun call(spec: CallSpec, plan: Plan? = null): Completion {
        currentCoroutineContext().ensureActive()
        val settings = config.read()
        val model = resolveModel(spec, settings)
        val key = settings.openRouterKey ?: throw MissingApiKeyError()
        val request = CompletionRequest(
            model = model,
            system = spec.system,
            user = spec.user,
            maxTokens = maxTokens(spec, model),
            jsonMode = spec.capability.isJson,
            image = spec.image,
            reasoning = models[model]?.reasoning,
        )
        return metered(Meter.Ai, plan) {
            val reply = provider.complete(request, key)
            val usage = normalizeUsage(reply.usage, prices)
            Sent(Completion(reply.text, usage), usage)
        }
    }

    /**
     * Runs one metered speech synthesis and returns the audio. Same order as [call]: the caller's
     * cancellation, the provider's key (a missing one touches nothing), the breaker with the clip's
     * code points as units, the provider call, then one usage row. The cost is the model's
     * per-character price times the length, or unknown (never $0) for a provider without a price.
     * A failed call records nothing and is never retried here. Matches `gateway.synthesize_speech`.
     */
    suspend fun synthesizeSpeech(request: SpeechRequest): ByteArray {
        currentCoroutineContext().ensureActive()
        val settings = config.read()
        val key = when (request.provider) {
            TtsProviderId.OpenRouter -> settings.openRouterKey ?: throw MissingApiKeyError()
            TtsProviderId.Google -> settings.googleTtsKey ?: throw MissingApiKeyError("Google Cloud TTS")
            TtsProviderId.Mms, TtsProviderId.KurdishTts -> throw MissingApiKeyError(request.provider.wire)
        }
        val units = request.text.codePointLength()
        return metered(Meter.Tts, units = units) {
            val audio = speech.synthesize(request, key)
            val model = request.model
            Sent(
                audio,
                Usage(
                    inputTokens = 0,
                    cachedInputTokens = 0,
                    outputTokens = 0,
                    provider = request.provider.wire,
                    model = model?.id ?: request.voice.orEmpty(),
                    cost = model?.let { units * it.pricePerChar },
                ),
            )
        }
    }

    /** Google's voices for [locale]: free metadata, not metered. Throws [MissingApiKeyError] without a key. */
    suspend fun googleVoices(locale: String?): List<GoogleVoice> {
        val key = config.read().googleTtsKey ?: throw MissingApiKeyError("Google Cloud TTS")
        return speech.googleVoices(key, locale)
    }

    /** The result of a provider call and the usage to record for it. */
    private class Sent<T>(val result: T, val usage: Usage)

    /**
     * Steps 3 to 6 for one meter ([units] is the character count of a speech call). The caller has already done steps 1 and 2.
     */
    private suspend fun <T> metered(meter: Meter, plan: Plan? = null, units: Int = 0, send: suspend () -> Sent<T>): T {
        ensureSeeded()
        circuit.recordAndCheck(meter, plan, units)
        return withContext(NonCancellable) {
            val sent = send()
            record(meter, sent.usage)
            sent.result
        }
    }

    private suspend fun record(meter: Meter, usage: Usage) {
        val entry = UsageEntry(
            meter = meter,
            provider = usage.provider,
            model = usage.model,
            inputTokens = usage.inputTokens,
            cachedInputTokens = usage.cachedInputTokens,
            outputTokens = usage.outputTokens,
            cost = usage.cost,
        )
        // The call already happened: losing the row is bad, but must not lose its result too.
        try {
            usageLog.record(entry)
        } catch (e: StorageError) {
            onStorageError(e)
        }
    }

    private suspend fun ensureSeeded() {
        if (!circuit.needsSeed) return
        seedLock.withLock {
            if (!circuit.needsSeed) return
            try {
                circuit.seed(usageLog.recentForBreaker(seedWindow).map { it.toSeedRow() })
            } catch (e: StorageError) {
                onStorageError(e)
            }
        }
    }

    // An unpriced row seeds as free, as in Python (the log stores unpriced as cost 0).
    private fun RecentUsage.toSeedRow() = SeedRow(meter, age = clock.now() - createdAt, costUsd = cost ?: 0.0)

    /** The model for [spec]: its override, else the user's choice, else the registry default; it must serve the capability. */
    private fun resolveModel(spec: CallSpec, settings: AiSettings): String {
        val override = spec.model
        val (model, setting) = if (override != null) {
            if (models[override] == null) throw ModelCapabilityError("The model override '$override' is not in the model registry.")
            override to "model override"
        } else {
            val kind = spec.capability.modelKind
            val chosen = settings.chosenModel(kind)?.takeIf { it.isNotEmpty() }
            (chosen ?: models.defaultModel(kind)) to if (kind == DefaultModelKind.Vision) "openRouterVisionModel" else "openRouterModel"
        }
        spec.capability.required.forEach { models.requireCapability(model, it, setting) }
        return model
    }

    private fun maxTokens(spec: CallSpec, model: String): Int {
        val wanted = spec.maxTokens ?: if (spec.capability.isVision) ai.defaultVisionMaxTokens else ai.defaultTextMaxTokens
        return models[model]?.let { minOf(wanted, it.maxOutputTokens) } ?: wanted
    }

    /**
     * Loads OpenRouter's current list prices when the copy is over an hour old. Free metadata, not
     * a paid call: no breaker, no usage row. At most one attempt per five minutes whatever its
     * outcome, and a concurrent refresh is skipped; a failure keeps the last prices.
     * Matches `gateway.refresh_model_prices_if_stale`.
     */
    suspend fun refreshModelPricesIfStale() {
        val now = clock.now()
        prices.updatedAt?.let { if (now - it < ai.pricesMaxAge) return }
        if (!priceRefreshLock.tryLock()) return
        try {
            lastPriceRefresh?.let { if (now - it < ai.pricesRetryAfter) return }
            lastPriceRefresh = now
            try {
                prices.update(provider.modelPrices())
            } catch (_: AiRequestException) {
                // Keeps the last prices; the next attempt waits for the retry interval.
            } catch (_: IllegalArgumentException) {
                // A reply that is not a model list, likewise.
            }
        } finally {
            priceRefreshLock.unlock()
        }
    }

    companion object {
        /** A gateway over the real OpenRouter transport. */
        fun openRouter(
            config: AiConfig,
            models: ModelRegistry,
            prices: ModelPrices,
            circuit: AiCircuit,
            usageLog: UsageLog,
            limits: AiBreakerLimits,
            ai: AiLimits,
            clock: Clock,
            onStorageError: (StorageError) -> Unit = {},
        ) = Gateway(OpenRouterProvider(ai), config, models, prices, circuit, usageLog, limits, ai, clock, onStorageError, HttpSpeech())
    }
}
