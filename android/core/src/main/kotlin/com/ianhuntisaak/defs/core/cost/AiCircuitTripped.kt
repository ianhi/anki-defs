package com.ianhuntisaak.defs.core.cost

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlin.math.round
import kotlin.time.Duration
import kotlin.time.DurationUnit

/** What a trip counts: paid calls, or characters of speech for the TTS budget. */
enum class TripUnit(val wire: String) {
    Calls("calls"),
    Characters("characters"),
}

/** What the UI shows for a trip or a refused plan: plain language and what to do. Matches `to_notice()`. */
@Serializable
data class CircuitNotice(
    val title: String,
    val message: String,
    val advice: List<String>,
    val severity: Severity,
    /** Seconds until the breaker reopens by itself; null when only a reset helps. */
    val retryAfter: Double?,
    val latched: Boolean,
    val window: String,
) {
    @Serializable
    enum class Severity {
        @SerialName("warning") Warning,
        @SerialName("critical") Critical,
    }
}

/**
 * A paid call was blocked by the breaker, or a work plan was refused before any call. Matches
 * `ai_circuit.AICircuitTripped`, `PlanRefused` and `PlanExhausted`.
 *
 * Deliberately not a `RuntimeException`: route code catches those around AI calls and would turn
 * a trip into a generic error. It is reported in exactly two places (`Sse.kt`, `WebApp.kt`).
 */
sealed class AiCircuitTripped(message: String) : Exception(message) {
    abstract val notice: CircuitNotice

    /** A window's limit was exceeded, or a latched or cooling breaker refused the call. */
    class WindowExceeded(
        val window: String,
        val unit: TripUnit,
        val count: Int,
        val limit: Int,
        val span: Duration,
        val cooldown: Cooldown,
    ) : AiCircuitTripped(
        "AI request blocked by circuit breaker: $count ${unit.wire} in ${span.inWholeSeconds}s " +
            "exceeded the $window limit of $limit. A runaway loop is the likely cause (${cooldown.describe()}).",
    ) {
        val latched: Boolean get() = cooldown == Cooldown.UntilReset

        /** Seconds until the breaker reopens; null when latched. */
        val retryAfter: Double? get() = (cooldown as? Cooldown.For)?.duration?.toSeconds()

        override val notice: CircuitNotice
            get() {
                val what = if (unit == TripUnit.Characters) "characters of speech" else "AI requests"
                val resume = when (cooldown) {
                    Cooldown.UntilReset ->
                        "The hourly safety limit was reached, so AI requests are paused until you reset the breaker. " +
                            "Use the reset button in the alert banner (or POST /api/ai/circuit/reset), after " +
                            "checking the Usage page for what was being called."
                    is Cooldown.For ->
                        "Requests will resume automatically in about ${cooldown.duration.inWholeSeconds} seconds if nothing is looping."
                }
                return CircuitNotice(
                    title = "AI requests paused to prevent runaway cost",
                    message = "The app tried to make $count $what in ${span.inWholeSeconds} seconds — far more than " +
                        "normal use. That almost always means something is stuck in a loop, so further AI calls " +
                        "have been blocked to protect against unexpected charges.",
                    advice = listOf(
                        "Reload this page (or close the Reader tab) to clear any request that is stuck retrying.",
                        "If you just turned on a feature like the comprehensibility check, leave it off until you know what triggered this.",
                        resume,
                    ),
                    severity = if (latched) CircuitNotice.Severity.Critical else CircuitNotice.Severity.Warning,
                    retryAfter = retryAfter,
                    latched = latched,
                    window = window,
                )
            }
    }

    /** A declared work plan does not fit the allowance; nothing was called. */
    class PlanRefused(
        val label: String,
        val requested: Int,
        val available: Int,
        val limit: Int,
        val span: Duration,
        /** How long until enough earlier calls age out, or null when waiting would not help. */
        val wait: Duration?,
        val window: String,
    ) : AiCircuitTripped(
        "$label needs $requested AI calls but only $available fit the $window allowance ($limit per ${span.inWholeSeconds}s).",
    ) {
        override val notice: CircuitNotice
            get() {
                val minutes = span.roundedMinutes()
                val advice = buildList {
                    if (wait != null) {
                        add(
                            "Wait about ${wait.roundedMinutes()} minute(s) for earlier batch calls to age out " +
                                "of the allowance, then start it again.",
                        )
                    }
                    add("Or do it in smaller batches (at most about $limit AI calls per $minutes minutes in total).")
                    add(
                        "Resetting the breaker (reset button, or POST /api/ai/circuit/reset) clears the count, " +
                            "but only do that if you are sure nothing is looping.",
                    )
                }
                return CircuitNotice(
                    title = "That job is bigger than the AI allowance",
                    message = "$label needs $requested AI calls. The allowance for deliberate batch work is " +
                        "$limit calls per $minutes minutes, and $available are free right now. Nothing was sent to the AI.",
                    advice = advice,
                    severity = CircuitNotice.Severity.Warning,
                    retryAfter = wait?.toSeconds(),
                    latched = false,
                    window = window,
                )
            }
    }

    /** A call carried a work plan whose declared calls are all used; nothing was called and the breaker stays closed. */
    class PlanExhausted(val label: String, val declared: Int) : AiCircuitTripped(
        "$label used all $declared AI calls it was approved for; the next call was refused.",
    ) {
        override val notice: CircuitNotice
            get() = CircuitNotice(
                title = "That job used up its AI calls",
                message = "$label stopped: it used all $declared AI calls it was approved for " +
                    "(some replies needed repairs). Nothing more was charged.",
                advice = listOf("What was finished before it stopped is kept. Start the job again for the rest."),
                severity = CircuitNotice.Severity.Warning,
                retryAfter = null,
                latched = false,
                window = "plan",
            )
    }
}

private fun Cooldown.describe() = when (this) {
    Cooldown.UntilReset -> "manual reset required"
    is Cooldown.For -> "retry in ~${duration.inWholeSeconds}s"
}

internal fun Duration.toSeconds(): Double = toDouble(DurationUnit.SECONDS)

/** Minutes rounded half to even (as kotlin.math.round does), never below 1. */
private fun Duration.roundedMinutes(): Int = maxOf(1, round(toSeconds() / 60).toInt())
