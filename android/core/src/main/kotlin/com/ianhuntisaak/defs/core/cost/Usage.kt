package com.ianhuntisaak.defs.core.cost

import com.ianhuntisaak.defs.core.shared.ModelPrices
import java.util.concurrent.atomic.AtomicReference

/**
 * What a provider reported for one call. A count it left out stays null: the call is then priced
 * only by [cost], never as if the missing count were zero.
 */
data class RawUsage(
    val inputTokens: Long? = null,
    val cachedInputTokens: Long? = null,
    val outputTokens: Long? = null,
    val model: String? = null,
    val provider: String? = null,
    /** The provider's own USD charge for the call; authoritative when present. */
    val cost: Double? = null,
)

/**
 * The usage of one paid call, or the sum of several ([plus], [UsageAccumulator]).
 *
 * A null [cost] means the price is unknown (the call happened, what it cost is not): it is
 * recorded as unpriced and never as $0.
 */
data class Usage(
    val inputTokens: Long,
    val cachedInputTokens: Long,
    val outputTokens: Long,
    val provider: String,
    val model: String,
    val cost: Double?,
) {
    val priced: Boolean get() = cost != null

    /** Sums the counts and costs; provider and model stay this usage's, and an unknown price on either side is unknown. */
    operator fun plus(other: Usage) = Usage(
        inputTokens = inputTokens + other.inputTokens,
        cachedInputTokens = cachedInputTokens + other.cachedInputTokens,
        outputTokens = outputTokens + other.outputTokens,
        provider = provider,
        model = model,
        cost = if (cost != null && other.cost != null) cost + other.cost else null,
    )
}

/**
 * USD cost from the registry, or null when the model is unpriced: null (never 0.0) keeps an
 * unpriced model from being reported as free. Matches `_utils.price_tokens`.
 */
fun ModelPrices.priceTokens(model: String, inputTokens: Long, outputTokens: Long): Double? =
    perMillion(model)?.let { (inputTokens * it.input + outputTokens * it.output) / 1_000_000 }

/**
 * Provider usage to recorded [Usage]: the one costing site. A provider-reported cost wins; else
 * the price from [prices] when both token counts are known; else the cost is unknown. Matches
 * `gateway.normalize_usage`. [defaultProvider] names the provider when the usage does not.
 */
fun normalizeUsage(raw: RawUsage?, prices: ModelPrices, defaultProvider: String = "openrouter"): Usage {
    val model = raw?.model.orEmpty()
    val cost = when {
        raw == null -> null
        raw.cost != null -> raw.cost
        raw.inputTokens != null && raw.outputTokens != null -> prices.priceTokens(model, raw.inputTokens, raw.outputTokens)
        else -> null
    }
    return Usage(
        inputTokens = raw?.inputTokens ?: 0,
        cachedInputTokens = raw?.cachedInputTokens ?: 0,
        outputTokens = raw?.outputTokens ?: 0,
        provider = raw?.provider?.takeIf { it.isNotEmpty() } ?: defaultProvider,
        model = model,
        cost = cost,
    )
}

/**
 * The one place usage from several calls is added together (a primary call plus a heal retry, a
 * fan-out): add each call's usage, read the sum from [total]. Adding, never overwriting, is the
 * point. Matches `_utils.UsageAccumulator`. Thread-safe: concurrent [add]s all count.
 */
class UsageAccumulator {
    private val sum = AtomicReference<Usage?>(null)

    fun add(usage: Usage?) {
        if (usage != null) sum.updateAndGet { it?.plus(usage) ?: usage }
    }

    /** The summed usage, or null when nothing was added. */
    fun total(): Usage? = sum.get()
}
