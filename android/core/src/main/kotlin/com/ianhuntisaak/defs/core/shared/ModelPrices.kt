package com.ianhuntisaak.defs.core.shared

import kotlin.time.Clock
import kotlin.time.Instant

/**
 * Per-model prices: OpenRouter's live list prices over the registry's. A model with neither is
 * unpriced (null), never free. Thread-safe: readers see one immutable [Live] value, replaced
 * whole by [update]. Matches `models.price_per_million`, `set_live_prices`, `current_prices`.
 */
class ModelPrices(private val registry: ModelRegistry, private val clock: Clock) {
    private class Live(val prices: Map<String, PricePerMillion>, val updatedAt: Instant?)

    @Volatile
    private var live = Live(emptyMap(), updatedAt = null)

    /** When the live prices were last replaced; null while only registry prices are in use. */
    val updatedAt: Instant? get() = live.updatedAt

    /** Replaces the live prices with [prices] (a successful refresh from OpenRouter). */
    fun update(prices: Map<String, PricePerMillion>) {
        live = Live(prices.toMap(), clock.now())
    }

    /** The live price, else the registry's; null when the model has neither. */
    fun perMillion(modelId: String): PricePerMillion? =
        live.prices[modelId] ?: registry[modelId]?.pricing

    /** Prices of every registry model plus [extraModelIds] (e.g. a custom model in use). */
    fun current(extraModelIds: Collection<String> = emptyList()): Map<String, PricePerMillion> =
        (registry.models.keys + extraModelIds).distinct().mapNotNull { id -> perMillion(id)?.let { id to it } }.toMap()
}
