package com.ianhuntisaak.defs.core.cost

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlin.time.Duration
import kotlin.time.Duration.Companion.seconds

/**
 * The `aiBreaker` object of `shared/data/limits.json`: the breaker's thresholds. Python reads the
 * same object (`limits.AI_BREAKER`).
 */
@Serializable
data class AiBreakerLimits(
    val aiWindows: List<WindowSpec>,
    val ttsWindows: List<WindowSpec>,
    val planWindow: WindowSpec,
    val ttsCharBudgetUsd: Double,
    val ttsCharWindowSeconds: Int,
    val refusalVisibleSeconds: Int,
    val bulkWorkers: Int,
    val confirmAboveCalls: Int,
) {
    val ttsCharWindow: Duration get() = ttsCharWindowSeconds.seconds
    val refusalVisible: Duration get() = refusalVisibleSeconds.seconds
}

/** One window as written in `limits.json`: `latch: true` means a manual reset, else `cooldownSeconds`. */
@Serializable
data class WindowSpec(
    val name: String,
    val seconds: Int,
    val limit: Int,
    val cooldownSeconds: Int? = null,
    val latch: Boolean = false,
) {
    fun toWindow(): Window {
        val cooldown = when {
            latch -> Cooldown.UntilReset
            cooldownSeconds != null -> Cooldown.For(cooldownSeconds.seconds)
            else -> throw IllegalArgumentException("window $name needs latch or cooldownSeconds")
        }
        return Window(name, seconds.seconds, limit, cooldown)
    }
}

/** A sliding window of paid calls: more than [limit] within [span] trips the breaker. */
data class Window(val name: String, val span: Duration, val limit: Int, val cooldown: Cooldown)

/** How long the breaker stays open after a window trips. */
sealed interface Cooldown {
    /** Reopens by itself after [duration]. */
    data class For(val duration: Duration) : Cooldown

    /** Stays open until an explicit reset. */
    data object UntilReset : Cooldown
}

@Serializable
private class LimitsFile(val aiBreaker: AiBreakerLimits)

private val limitsJson = Json { ignoreUnknownKeys = true }

/** Reads the `aiBreaker` limits out of the text of `shared/data/limits.json`. */
fun parseAiBreakerLimits(limitsJsonText: String): AiBreakerLimits =
    limitsJson.decodeFromString<LimitsFile>(limitsJsonText).aiBreaker
