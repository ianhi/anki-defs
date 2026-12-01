package com.ianhuntisaak.defs.core.cost

import kotlinx.serialization.Serializable
import kotlin.time.Duration

/** A paid call from the persisted usage log, to seed the breaker with after a restart. */
data class SeedRow(val meter: Meter, val age: Duration, val costUsd: Double)

/** The breaker's state for the UI banner. Matches `ai_circuit.status()`; seconds are wire doubles. */
@Serializable
data class BreakerStatus(
    val open: Boolean,
    val latched: Boolean,
    val retryAfter: Double?,
    val reason: String?,
    val notice: CircuitNotice?,
    val tripCount: Int,
    /** The AI storm windows; the last is the latched ceiling and counts plan calls too. */
    val windows: List<WindowStatus>,
    val plan: PlanStatus,
    /** The notice of a recently refused plan. */
    val refusal: CircuitNotice?,
    val ttsWindows: List<WindowLimit>,
    val ttsChars: CharBudgetStatus,
) {
    @Serializable
    data class WindowStatus(val name: String, val seconds: Double, val limit: Int, val count: Int)

    @Serializable
    data class WindowLimit(val name: String, val seconds: Double, val limit: Int)

    @Serializable
    data class PlanStatus(val seconds: Double, val limit: Int, val used: Int, val reserved: Int)

    @Serializable
    data class CharBudgetStatus(val seconds: Double, val limit: Int, val used: Int)
}
